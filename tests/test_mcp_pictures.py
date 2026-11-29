"""MCP results carry the pictures they name as JPEG images after the text, by the rule the headless loop uses."""
import asyncio
import base64
import io
import os
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from PIL import Image

from reelsmith import mcp_server, pictures, tools
from reelsmith.agent import tools as AT

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "film"
    assert tools.new_project(str(root)).ok
    return root


def picture(path: Path, size=(2400, 1350), mode="RGB") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, size, (40, 90, 160, 128) if mode == "RGBA" else (40, 90, 160)).save(path)
    return path


def decoded(block) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(block.data)))


def test_one_rule_for_the_loop_and_the_server():
    assert AT.PICTURE_TOOLS is pictures.PICTURE_TOOLS and AT.PICTURES_LINE == pictures.PICTURES_LINE
    assert (AT.PICTURES_MAX, AT.STILLS_WITH_SHEETS) == (pictures.PICTURES_MAX, pictures.STILLS_WITH_SHEETS) == (20, 4)
    assert pictures.shows_pictures("preview", {}) and not pictures.shows_pictures("describe", {})
    assert not pictures.shows_pictures("stock", {}) and pictures.shows_pictures("stock", {"name": "ann"})


def test_an_import_comes_back_with_its_picture(project, tmp_path):
    src = picture(tmp_path / "wide.png")
    result = tools.import_asset(str(project), "wide", str(src))
    blocks = mcp_server.content("import_asset", {"project": str(project)}, result)
    assert [b.type for b in blocks] == ["text", "image"]
    assert blocks[0].text.startswith(str(result)) and pictures.PICTURES_LINE in blocks[0].text
    assert blocks[1].mime_type == "image/jpeg"
    im = decoded(blocks[1])
    assert im.format == "JPEG" and im.size == (mcp_server.MCP_EDGE, 675)


def sheets(project, count, size=(300, 200)) -> str:
    for i in range(count):
        picture(project / "build" / f"sheet_{i:02d}.png", size)
    picture(project / "build" / "still.png", (300, 200))
    return "stills: build/still.png\n" + "\n".join(f"build/sheet_{i:02d}.png" for i in range(count))


def test_sheets_first_and_a_few_per_result(project, monkeypatch):
    monkeypatch.delenv(mcp_server.IMAGES_ENV, raising=False)
    blocks = mcp_server.content("review", {"project": str(project)}, tools.ToolResult(sheets(project, 25)))
    assert len(blocks) == 1 + mcp_server.MCP_IMAGES
    shown = blocks[0].text.splitlines()[-1]
    assert shown.startswith(pictures.PICTURES_LINE) and "build/sheet_00.png" in shown
    assert "named only (20, open with Read if needed)" in shown and "build/still.png" in shown.split("named only")[1]


@pytest.mark.parametrize("raw, sent", [("0", 0), ("2", 2), ("20", 20), ("99", 20), ("-3", 0), ("many", 6)])
def test_the_environment_sets_how_many_images_a_result_sends(project, monkeypatch, raw, sent):
    monkeypatch.setenv(mcp_server.IMAGES_ENV, raw)
    text = sheets(project, 25)
    blocks = mcp_server.content("review", {"project": str(project)}, tools.ToolResult(text))
    assert len(blocks) == 1 + sent
    if not sent:
        assert blocks[0].text == text        # nothing sent, so no line saying what was


def test_one_result_of_real_size_sheets_stays_small(project, monkeypatch):
    monkeypatch.delenv(mcp_server.IMAGES_ENV, raising=False)
    (project / "build").mkdir(exist_ok=True)
    with Image.open(ROOT / "docs" / "media" / "preview.webp") as im:
        sheet = im.convert("RGB").resize((1280, 1440))
    for i in range(20):
        sheet.save(project / "build" / f"sheet_{i:02d}.png")
    text = "\n".join(f"build/sheet_{i:02d}.png" for i in range(20))
    blocks = mcp_server.content("review", {"project": str(project)}, tools.ToolResult(text))
    total = sum(len(b.data) for b in blocks[1:])
    assert len(blocks) == 1 + mcp_server.MCP_IMAGES and total < 2_500_000, total


def test_a_path_to_project_json_finds_the_pictures(project):
    picture(project / "build" / "still.png", (300, 200))
    blocks = mcp_server.content("preview", {"project": str(project / "project.json")},
                                tools.ToolResult("see build/still.png"))
    assert [b.type for b in blocks] == ["text", "image"]


def test_tools_that_only_list_pictures_send_none(project):
    picture(project / "build" / "still.png", (300, 200))
    blocks = mcp_server.content("describe", {"project": str(project)}, tools.ToolResult("see build/still.png"))
    assert [b.type for b in blocks] == ["text"] and blocks[0].text == "see build/still.png"


def test_a_failed_result_keeps_its_pictures_and_its_error_flag(project, tmp_path):
    picture(project / "build" / "still.png", (300, 200), "RGBA")      # alpha is flattened for JPEG
    result = tools.ToolResult("refused: look at build/still.png", ok=False)
    blocks = mcp_server.content("render", {"project": str(project)}, result)
    assert [b.type for b in blocks] == ["text", "image"] and decoded(blocks[1]).mode == "RGB"


def test_the_server_sends_images_over_mcp(project, tmp_path):
    src = picture(tmp_path / "wide.png")

    async def talk():
        async with Client(mcp_server.mcp) as c:
            return await c.call_tool("import_asset", {"project": str(project), "id": "wide", "source": str(src)})
    res = asyncio.run(talk())
    assert not res.is_error and [b.type for b in res.content] == ["text", "image"]
    assert decoded(res.content[1]).size == (mcp_server.MCP_EDGE, 675)


def test_the_stdio_server_starts_and_lists_its_tools(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"}
    params = StdioServerParameters(command=sys.executable, args=["-m", "reelsmith.mcp_server"], env=env,
                                   cwd=str(tmp_path))

    async def talk():
        async with Client(params) as c:
            return await c.list_tools()
    names = {t.name for t in asyncio.run(talk()).tools}
    assert names == set(tools.TOOLS)
