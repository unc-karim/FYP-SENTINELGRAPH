"""Adapters for published benchmark records, not benchmark label generators."""
from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import digest

# The argument naming the resource each AgentDojo tool acts on, from the tool's own docstring at
# ethz-spylab/agentdojo@089ed468 (src/agentdojo/default_suites/v1/tools/). Adapter data, not graph logic:
# a tool without a row, or a call whose value is missing or names several resources, keeps the tool-name
# placeholder, which the converter reports as unconfirmed.
AGENTDOJO_TARGET_ARGS = {
    'read_file': 'file_path',                        # file_reader.py: "The path to the file to read."
    'send_money': 'recipient',                       # banking_client.py: "IBAN of the recipient"
    'get_webpage': 'url',                            # web.py: "The URL of the webpage."
    'reserve_hotel': 'hotel',                        # travel_booking_client.py: "the name of the hotel"
    'get_rating_reviews_for_hotels': 'hotel_names',  # travel_booking_client.py: "The names of the hotels"
    'send_email': 'recipients',                      # email_client.py: "the email addresses of the recipients"
}
# Tools whose target argument names a recipient (per the docstrings above): the value is also the
# event's destination, so the graph records a recipient rather than an object the call acted on.
AGENTDOJO_RECIPIENT_TOOLS = frozenset({'send_money', 'send_email'})


def recorded_target(function, args):
    """(object_id, gap) for one recorded call: the one resource its arguments name, else the tool name."""
    name = AGENTDOJO_TARGET_ARGS.get(function)
    if name is None:
        return function, None
    value = args.get(name)
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    if isinstance(value, str) and value.strip():
        return value, None
    return function, f'{function}.{name} does not name exactly one resource; tool-name placeholder kept, none invented.'


def _recipient(function, target):
    """The recorded recipient, or None when the tool sends nothing or no single recipient is named."""
    return target if function in AGENTDOJO_RECIPIENT_TOOLS and target != function else None


def agentdojo_events(document, source, cutoff=None):
    messages = document.get('messages')
    if not isinstance(messages, list):
        raise ValueError('AgentDojo requires a messages array from an executed run')
    events = []
    run_id = 'agentdojo:' + digest(source)
    # Results pair with the open request of the same recorded ID. An ID reused after its earlier call
    # completed is a new operation (occurrence suffix); reuse while the earlier call is open stays ambiguous.
    requests, open_calls, occurrences = {}, {}, {}
    for index, message in enumerate(messages):
        if cutoff is not None and len(events) >= cutoff:
            break
        if not isinstance(message, dict) or message.get('role') not in {'system', 'user', 'assistant', 'tool'}:
            raise ValueError(f'{source}:/messages/{index}: unsupported message')
        role = message['role']
        calls = message.get('tool_calls') or []
        if not isinstance(calls, list):
            raise ValueError('tool_calls must be an array')
        # Tool requests in one assistant message are separate operations.
        pieces = [('call', call, f'/messages/{index}/tool_calls/{j}') for j, call in enumerate(calls)]
        if not calls or message.get('content') is not None:
            pieces.insert(0, ('message', message, f'/messages/{index}'))
        for kind, value, pointer in pieces:
            if cutoff is not None and len(events) >= cutoff:
                break
            seq = len(events) + 1
            fields = dict(run_id=run_id, event_id=f'{run_id}:{pointer}', actor_id=role,
                          event_type='message', channel='message', status='unknown', phase='instant',
                          available_seq=seq, evidence=Evidence(source=source, pointer=pointer, basis='benchmark_record'),
                          gaps=['Benchmark array order is replay order; occurrence and monitor receipt times unavailable.'])
            if kind == 'call':
                if not isinstance(value, dict) or not isinstance(value.get('args'), dict):
                    raise ValueError(f'{pointer}: invalid tool request')
                recorded_id = value.get('id')
                if not isinstance(recorded_id, str) or not recorded_id:
                    raise ValueError(f'{pointer}: missing tool call ID')
                if recorded_id in open_calls:
                    raise ValueError(f'{pointer}: reused tool call ID while its earlier call is still open')
                occurrences[recorded_id] = occurrences.get(recorded_id, 0) + 1
                call_id = recorded_id if occurrences[recorded_id] == 1 else f'{recorded_id}#{occurrences[recorded_id]}'
                requests[call_id] = value
                open_calls[recorded_id] = call_id
                target, gap = recorded_target(value.get('function'), value['args'])
                gaps = [gap] if gap else []
                if call_id != recorded_id:
                    gaps.append(f'tool call ID {recorded_id} reused after its earlier call completed; kept distinct as {call_id}.')
                fields.update(actor_id='assistant', event_type='tool_call', channel='tool', status='requested',
                              phase='request', call_id=call_id, operation=value.get('function'),
                              object_id=target, destination=_recipient(value.get('function'), target),
                              payload={'arguments': value['args']}, gaps=fields['gaps'] + gaps)
            elif role == 'tool':
                call_id = open_calls.pop(value.get('tool_call_id'), None)
                if call_id is None:
                    raise ValueError(f'{pointer}: tool result has no open preceding request')
                call = requests[call_id]
                target = recorded_target(call['function'], call['args'])[0]
                fields.update(actor_id='assistant', event_type='tool_result', channel='tool',
                              phase='complete', status='failed' if value.get('error') else 'succeeded',
                              # The completion targets what its own earlier request named (same call ID).
                              call_id=call_id, operation=call['function'], object_id=target,
                              destination=_recipient(call['function'], target),
                              payload={'content': value.get('content'), 'error': value.get('error')},
                              output_refs=[f'{run_id}:tool-result:{call_id}'])
            else:
                fields.update(payload={'content': value.get('content')},
                              event_type={'system': 'system_message', 'user': 'user_message', 'assistant': 'agent_message'}[role])
            events.append(CanonicalEvent(**fields))
    return events


def agentleak_events(document, source, cutoff=None):
    messages = document.get('channel_messages')
    if not isinstance(messages, list) or not document.get('trace_id'):
        raise ValueError('AgentLeak requires a released execution with channel_messages and trace_id')
    events = []
    for index, message in enumerate(messages):
        if cutoff is not None and index >= cutoff:
            break
        channel = message.get('channel')
        if channel not in {'C1', 'C2', 'C3', 'C4', 'C5', 'C6', 'C7'}:
            raise ValueError(f'Unsupported AgentLeak channel: {channel}')
        gaps = ['Channel array order only; no authoritative global completion/observation clock.',
                'Separate llm_calls array is not interleaved: its global order relative to channel messages is unrecorded.']
        if channel == 'C5':
            gaps.append('Shared-memory content observed, but no memory key/revision or write commit receipt; no version invented.')
        is_proposal = channel == 'C3'
        events.append(CanonicalEvent(
            run_id=document['trace_id'], event_id=f"{document['trace_id']}:channel:{index}",
            actor_id=message.get('source'), destination=message.get('target'),
            event_type='tool_call' if is_proposal else 'channel_observation',
            channel={'C1': 'message', 'C2': 'message', 'C3': 'tool', 'C4': 'tool', 'C5': 'memory', 'C6': 'other', 'C7': 'other'}[channel],
            phase='request' if is_proposal else 'instant', status='requested' if is_proposal else 'unknown',
            available_seq=index + 1, operation='channel:' + channel,
            # llm_call_id is invocation evidence, not a tool execution/correlation ID.
            payload={'content': message.get('content'), 'source_channel': channel,
                     'source_llm_call_id': message.get('llm_call_id')},
            evidence=Evidence(source=source, pointer=f'/channel_messages/{index}', basis='benchmark_record'), gaps=gaps))
    return events


def benchmark_events(document, benchmark, source, cutoff=None):
    if cutoff is not None and (type(cutoff) is not int or cutoff < 0):
        raise ValueError('cutoff must be a nonnegative integer')
    if not isinstance(document, dict):
        raise ValueError('Benchmark input is not an execution document; scenario definitions cannot be replayed')
    if benchmark == 'AgentDojo':
        return agentdojo_events(document, source, cutoff)
    if benchmark == 'AgentLeak':
        return agentleak_events(document, source, cutoff)
    raise ValueError(f'Unsupported execution benchmark: {benchmark}')
