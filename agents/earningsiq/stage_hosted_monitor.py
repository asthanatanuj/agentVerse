"""Patch a separately pulled EarningsIQ staging directory, keeping its ACP handler."""

import ast
import shutil
import sys
from pathlib import Path


def stage(target, shared):
    source_file = target / "agent.py"
    source = source_file.read_text()
    tree = ast.parse(source)
    entry = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "on_message"
        ),
        None,
    )
    if entry is None or not any(
        isinstance(node, ast.Assign)
        and any(
            isinstance(name, ast.Name) and name.id == "text" for name in node.targets
        )
        for node in entry.body
    ):
        raise ValueError(
            "Inspect the pulled EarningsIQ chat handler before adding the optional hook."
        )
    if "from hosted_autonomy import cycle" not in source:
        assignment = next(
            node
            for node in entry.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(name, ast.Name) and name.id == "text"
                for name in node.targets
            )
        )
        lines = source.splitlines(keepends=True)
        lines[assignment.end_lineno : assignment.end_lineno] = [
            (
                "    if receipt(ctx, sender, text):\n"
                "        return\n"
                "    autonomous = await handle(ctx, text)\n"
                "    if autonomous is not None:\n"
                "        await ctx.send(sender, response(autonomous))\n"
                "        return\n"
            )
        ]
        source = "".join(lines)
        # The initial ACP start envelope can arrive without a user command.
        # A greeting to that envelope steals the response slot from the command.
        source = source.replace(
            "if not text and not any(isinstance(item, StartSessionContent) for item in msg.content):",
            "if not text:",
        )
        marker = "agent.include(chat, publish_manifest=True)"
        if source.count(marker) != 1:
            raise ValueError(
                "Inspect how the pulled agent registers chat before staging."
            )
        hook = (
            "from hosted_autonomy import cycle, handle, presentation_cycle, receipt\n\n"
            "@agent.on_interval(period=60.0)\n"
            "async def monitor_interval(ctx: Context):\n"
            "    await cycle(ctx)\n\n"
            "@agent.on_interval(period=15.0)\n"
            "async def presentation_interval(ctx: Context):\n"
            "    await presentation_cycle(ctx)\n\n"
        )
        source = source.replace(marker, hook + marker)
        ast.parse(source)
        source_file.write_text(source)
    if "async def presentation_interval" not in source:
        before = "from hosted_autonomy import cycle, handle, receipt"
        if source.count(before) != 1:
            raise ValueError(
                "Inspect the deployed EarningsIQ scheduler hook before staging."
            )
        source = source.replace(
            before,
            "from hosted_autonomy import cycle, handle, presentation_cycle, receipt",
        )
        marker = "agent.include(chat, publish_manifest=True)"
        if source.count(marker) != 1:
            raise ValueError("Cannot safely register the presentation interval.")
        source = source.replace(
            marker,
            "@agent.on_interval(period=15.0)\n"
            "async def presentation_interval(ctx: Context):\n"
            "    await presentation_cycle(ctx)\n\n" + marker,
        )
        ast.parse(source)
        source_file.write_text(source)
    here = Path(__file__).resolve().parent
    for name in ("hosted_autonomy.py", "hosted_monitor.py", "presentation_flow.py"):
        shutil.copy2(here / name, target)
    shutil.copy2(here.parents[1] / "integrations" / "sec_client.py", target)
    shutil.copy2(shared, target / "agentiq_notifications.py")
    shutil.copy2(shared.with_name("agentiq_collab.py"), target / "agentiq_collab.py")
    shutil.copy2(shared.with_name("patchbay_policy.py"), target / "patchbay_policy.py")


if __name__ == "__main__":
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
