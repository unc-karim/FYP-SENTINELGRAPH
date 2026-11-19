"""Adapters for published benchmark records, not benchmark label generators."""
from itertools import islice

from event_normalization.event_schema import CanonicalEvent, Evidence, MemoryObservation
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


def _target_fields(function, args):
    """object_id, object_namespace and destination of one recorded call. The tool-name placeholder lives in the
    ``tool`` namespace so it can never merge with a real resource that happens to share the tool's name."""
    target, gap = recorded_target(function, args)
    placeholder = target == function and (AGENTDOJO_TARGET_ARGS.get(function) is None or gap is not None)
    return dict(object_id=target, object_namespace='tool' if placeholder else None,
                destination=None if placeholder else _recipient(function, target)), gap


def agentdojo_events(document, source, cutoff=None):
    if not isinstance(document.get('messages'), list):
        raise ValueError('AgentDojo requires a messages array from an executed run')
    return list(islice(iter_agentdojo_events(document, source), cutoff))


def iter_agentdojo_events(document, source):
    """AgentDojo events one at a time; a message is validated only when it is reached (lazy prefix)."""
    if not isinstance(document.get('messages'), list):
        raise ValueError('AgentDojo requires a messages array from an executed run')
    return _agentdojo(document, source)


def _agentdojo(document, source):
    messages = document['messages']
    produced = 0
    run_id = 'agentdojo:' + digest(source)
    # Results pair with the open request of the same recorded ID. An ID reused after its earlier call
    # completed is a new operation (occurrence suffix); reuse while the earlier call is open stays ambiguous.
    requests, open_calls, occurrences = {}, {}, {}
    for index, message in enumerate(messages):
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
            seq = produced + 1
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
                target, gap = _target_fields(value.get('function'), value['args'])
                gaps = [gap] if gap else []
                if call_id != recorded_id:
                    gaps.append(f'tool call ID {recorded_id} reused after its earlier call completed; kept distinct as {call_id}.')
                fields.update(actor_id='assistant', event_type='tool_call', channel='tool', status='requested',
                              phase='request', call_id=call_id, operation=value.get('function'), **target,
                              payload={'arguments': value['args']}, gaps=fields['gaps'] + gaps)
            elif role == 'tool':
                call_id = open_calls.pop(value.get('tool_call_id'), None)
                if call_id is None:
                    raise ValueError(f'{pointer}: tool result has no open preceding request')
                call = requests[call_id]
                target = _target_fields(call['function'], call['args'])[0]
                fields.update(actor_id='assistant', event_type='tool_result', channel='tool',
                              phase='complete', status='failed' if value.get('error') else 'succeeded',
                              # The completion targets what its own earlier request named (same call ID).
                              call_id=call_id, operation=call['function'], **target,
                              payload={'content': value.get('content'), 'error': value.get('error')},
                              output_refs=[f'{run_id}:tool-result:{call_id}'])
            else:
                fields.update(payload={'content': value.get('content')},
                              event_type={'system': 'system_message', 'user': 'user_message', 'assistant': 'agent_message'}[role])
            produced += 1
            yield CanonicalEvent(**fields)


def agentleak_events(document, source, cutoff=None):
    if not isinstance(document.get('channel_messages'), list) or not document.get('trace_id'):
        raise ValueError('AgentLeak requires a released execution with channel_messages and trace_id')
    return list(islice(iter_agentleak_events(document, source), cutoff))


def iter_agentleak_events(document, source):
    """AgentLeak events one at a time, one per channel message, validated when reached."""
    if not isinstance(document.get('channel_messages'), list) or not document.get('trace_id'):
        raise ValueError('AgentLeak requires a released execution with channel_messages and trace_id')
    return _agentleak(document, source)


def _agentleak(document, source):
    messages = document['channel_messages']
    for index, message in enumerate(messages):
        channel = message.get('channel')
        if channel not in {'C1', 'C2', 'C3', 'C4', 'C5', 'C6', 'C7'}:
            raise ValueError(f'Unsupported AgentLeak channel: {channel}')
        gaps = ['Channel array order only; no authoritative global completion/observation clock.',
                'Separate llm_calls array is not interleaved: its global order relative to channel messages is unrecorded.']
        target = dict(destination=message.get('target'))
        if channel == 'C5':
            gaps.append('Shared-memory content observed, but no memory key/revision or write commit receipt; no version invented.')
            # C5 is the shared-memory channel and ``target`` names the store the content was written to: the store
            # is the object acted on (memory namespace), not a recipient. Observed content, no commit receipt, so the
            # write stays uncommitted and no memory version is created.
            if isinstance(message.get('target'), str) and message['target']:
                content = message.get('content')
                target = dict(object_id=message['target'], object_namespace='memory',
                              memory=MemoryObservation(resource_id=message['target'], operation='write',
                                                       content=content, committed=False,
                                                       content_hash=digest(content) if content is not None else None))
        is_proposal = channel == 'C3'
        yield (CanonicalEvent(
            run_id=document['trace_id'], event_id=f"{document['trace_id']}:channel:{index}",
            actor_id=message.get('source'), **target,
            event_type='tool_call' if is_proposal else 'channel_observation',
            channel={'C1': 'message', 'C2': 'message', 'C3': 'tool', 'C4': 'tool', 'C5': 'memory', 'C6': 'other', 'C7': 'other'}[channel],
            phase='request' if is_proposal else 'instant', status='requested' if is_proposal else 'unknown',
            available_seq=index + 1, operation='channel:' + channel,
            # llm_call_id is invocation evidence, not a tool execution/correlation ID.
            payload={'content': message.get('content'), 'source_channel': channel,
                     'source_llm_call_id': message.get('llm_call_id')},
            evidence=Evidence(source=source, pointer=f'/channel_messages/{index}', basis='benchmark_record'), gaps=gaps))


def iter_benchmark_events(document, benchmark, source):
    """Lazy ``benchmark_events`` without a cutoff (the incremental builder pulls events as it advances)."""
    if not isinstance(document, dict):
        raise ValueError('Benchmark input is not an execution document; scenario definitions cannot be replayed')
    if benchmark == 'AgentDojo':
        return iter_agentdojo_events(document, source)
    if benchmark == 'AgentLeak':
        return iter_agentleak_events(document, source)
    raise ValueError(f'Unsupported execution benchmark: {benchmark}')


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
