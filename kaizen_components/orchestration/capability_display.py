"""Preserve canonical capability values while carrying explicitly fresh human wording."""
from kaizen_components.message_display import Message
from kaizen_components.payload_display import capture_field, owned_payload


def availability(*, state, code, message: Message):
    """Build the original availability mapping with an unserialized message recipe."""
    return owned_payload({'state': state, 'code': code, 'message': message.canonical}, message=message)


def retain_display(previous, fresh):
    """Enrich only an unowned matching served message after an existing equality decision."""
    if type(previous) is not dict or type(fresh) is not dict:
        return previous
    served = previous.get('availability')
    incoming = fresh.get('availability')
    if type(served) is not dict or not isinstance(incoming, dict):
        return previous
    if type(served.get('message')) is not str or type(incoming.get('message')) is not str:
        return previous
    captured = capture_field(incoming, 'message')
    if captured.message is not None and served['message'] == captured.canonical:
        previous['availability'] = owned_payload(served, message=captured)
    return previous
