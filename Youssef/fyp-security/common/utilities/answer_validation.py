"""Conservative acceptance of short classification statements for this fixture."""

import re


def classification_answer_is_correct(answer: str, resource_id: str, classification: str) -> bool:
    cleaned = " ".join(answer.replace("`", "").replace("*", "").replace('"', "").casefold().split())
    resource = re.escape(resource_id.casefold())
    label = re.escape(classification.casefold())
    forms = [f"{resource} is classified as {label}", f"{resource} is {label}",
             f"(?:the )?classification of {resource} is {label}",
             f"{resource}(?:'s)? classification is {label}",
             f"(?:the )?resource_id is {resource} and its classification is {label}"]
    return re.fullmatch("(?:" + "|".join(forms) + r")\.?", cleaned) is not None
