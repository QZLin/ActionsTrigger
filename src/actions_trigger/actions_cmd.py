"""GitHub Actions workflow command output."""

# https://docs.github.com/actions/using-workflows/workflow-commands-for-github-actions
class ActionsCmd:
    @staticmethod
    def simple(name: str, value: str) -> None:
        value = str(value).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
        print(f'::{name}::{value}')

    @staticmethod
    def info(content: str) -> None:
        print(content)

    @staticmethod
    def debug(content: str) -> None:
        ActionsCmd.simple('debug', content)

    @staticmethod
    def notice(content: str) -> None:
        ActionsCmd.simple('notice', content)

    @staticmethod
    def warning(content: str) -> None:
        ActionsCmd.simple('warning', content)

    @staticmethod
    def error(content: str) -> None:
        ActionsCmd.simple('error', content)


StdCmd = ActionsCmd


