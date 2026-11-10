"""Public failure text is separate from retained technical execution evidence."""

REQUEST_FAILED = "I couldn't complete that request. Please try again or clarify what you want me to do."
ROUTING_FAILED = "I couldn't reliably understand that request. Please clarify the list or item and the action you want."
INTERRUPTED = "That request was interrupted. It was not retried automatically. Please submit it again to continue."


class RoutingError(ValueError):
    """Classification exhausted its bounded repair; no workflow was executed."""


def public_failure_message(result):
    if result.get("user_message") in {REQUEST_FAILED, ROUTING_FAILED, INTERRUPTED}:
        return result["user_message"]
    return ROUTING_FAILED if result.get("error_type") == "RoutingError" else REQUEST_FAILED
