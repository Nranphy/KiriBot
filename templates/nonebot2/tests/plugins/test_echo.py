from nonebot_plugin_alconna import Alconna, Args, MultiVar
from plugins.echo import render_echo


def test_echo_command_accepts_multiple_words() -> None:
    command = Alconna("echo", Args["content", MultiVar(str)])

    result = command.parse("echo hello world")

    assert result.matched
    assert render_echo(result.all_matched_args["content"]) == "hello world"
