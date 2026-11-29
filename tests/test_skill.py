"""The reelsmith Agent Skill and the plugin and marketplace manifests (the repository root is the plugin)."""
import json
from pathlib import Path

try:
    import tomllib
except ImportError:                 # Python 3.10: the pyproject asserts are skipped
    tomllib = None

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "reelsmith" / "SKILL.md"


def _frontmatter(text: str) -> dict:
    head = text.split("---", 2)[1]
    out = {}
    for line in head.strip().splitlines():
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def test_skill_follows_the_agent_skills_format():
    text = SKILL.read_text(encoding="utf-8")
    meta = _frontmatter(text)
    assert meta["name"] == SKILL.parent.name == "reelsmith"
    assert 0 < len(meta["description"]) <= 1024 and "video" in meta["description"]
    assert len(text.splitlines()) < 120 and "manual(project)" in text
    # the story workflow comes first, the editor manual after it
    assert text.index("story.json") < text.index("## Everything else") and "docs/story.md" in text


def test_agent_guides_cover_footage_and_what_costs_money():
    # the skill and the MCP server's instructions: both ways in, the same paid list
    from reelsmith import mcp_server, runner
    for text in (SKILL.read_text(encoding="utf-8"), mcp_server.INSTRUCTIONS):
        plain = text.replace("`", "")
        for word in ("probe", "frames", "scenes", "silences", "transcribe", "ripple_delete", "src:<clip>@", "speak",
                     "locale"):
            assert word in plain, word
        assert "speak, animate and transcribe cost money" in plain and "draw spends" in plain
    brief = runner.first_prompt(Path("p"), "Trim my recording to 60 s.")
    assert "Edit the material it names" in brief and "silences" in brief and "research and script" in brief


def test_plugin_and_marketplace_manifests():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    (entry,) = market["plugins"]
    plugin_dir = (ROOT / entry["source"]).resolve()
    plugin = json.loads((plugin_dir / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert entry["source"] == "./" and plugin_dir == ROOT
    assert entry["name"] == plugin["name"] == market["name"] == "reelsmith"
    assert (plugin_dir / "skills" / "reelsmith" / "SKILL.md").is_file()
    server = plugin["mcpServers"]["reelsmith"]
    # uv runs this checkout as an editable project: the manual and the renderer are read from the plugin folder
    assert server["command"] == "uv" and server["args"][:2] == ["run", "--quiet"]
    assert server["args"][server["args"].index("--project") + 1] == "${CLAUDE_PLUGIN_ROOT}"
    assert server["env"]["UV_PROJECT_ENVIRONMENT"].startswith("${CLAUDE_PLUGIN_DATA}")
    if tomllib is not None:
        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        from reelsmith import __version__
        assert plugin["version"] == pyproject["project"]["version"] == __version__
        assert server["args"][-1] in pyproject["project"]["scripts"]
        assert server["args"][server["args"].index("--extra") + 1] in pyproject["project"]["optional-dependencies"]
        # PyPI's summary says what the plugin says: an editing harness, no canvas or genre
        summary = pyproject["project"]["description"]
        assert summary.startswith("A video editing harness for AI coding agents") and "vertical" not in summary
