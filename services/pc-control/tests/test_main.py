import socket

import pytest

from pc_control.__main__ import serve


def test_a_second_copy_fails_instead_of_sharing_the_port():
    async def app(scope, receive, send): ...

    with socket.socket() as first:
        first.bind(("127.0.0.1", 0))
        first.listen()
        with pytest.raises(SystemExit):
            serve(app, first.getsockname()[1])
