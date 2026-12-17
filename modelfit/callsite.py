"""What a scanner knows about one API call."""

from dataclasses import dataclass, field


class Unknown:
    """A value that is present in the code but can't be read without running it."""

    def __repr__(self):
        return "UNKNOWN"


UNKNOWN = Unknown()


@dataclass
class CallSite:
    path: str
    line: int
    method: str
    model: str | None = None
    model_origin: str = "unknown"  # literal, variable, env default, inferred, unknown
    params: dict = field(default_factory=dict)
    opaque_params: bool = False  # **kwargs or ...spread hides some parameters
    positional_read: bool = False
    swallows_errors: bool = False
