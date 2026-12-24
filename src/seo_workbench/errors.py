"""The one exception type library code raises for expected failures."""


class WorkbenchError(Exception):
    """Missing input, bad configuration or a refused API call.

    Library code raises it instead of exiting; the CLI prints the message and exits with
    code 2. Anything else that escapes is a bug and keeps its traceback.
    """
