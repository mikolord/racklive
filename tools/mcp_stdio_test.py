"""Run with uv run --isolated --with 'mcp>=1.12,<2' tools/mcp_stdio_test.py"""
import asyncio,sys,tempfile
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def check():
    with tempfile.TemporaryDirectory() as t:
        spec=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('racklive_mcp.py').resolve())],
                                   env={'RACKLIVE_GRANT':str(Path(t)/'absent')})
        async with stdio_client(spec) as streams, ClientSession(*streams) as session:
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools}=={'computer','open','close','screenshot','mouse','key'}
            assert (await session.call_tool('computer',{})).isError
            assert (await session.call_tool('screenshot',{})).isError
            assert not (await session.call_tool('close',{})).isError
            print('MCP SDK stdio OK')
asyncio.run(check())
