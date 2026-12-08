"""收录 WorkWeb 和运行所需的共享资源。"""

from pathlib import Path
from runpy import run_path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class WebAssetsHook(BuildHookInterface):
    def initialize(self, version, build_data):
        root = Path(self.root)
        layout = run_path(str(root / "src/omni/adapters/workweb_assets.py"))
        public = layout["WORKWEB_PUBLIC_FILES"]
        entry_files = layout["WORKWEB_ENTRY_FILES"]
        workweb_target = Path(layout["WORKWEB_DIRECTORY"])
        candidates = (
            (root.parent / "web", root.parent / "WorkWeb/ui"),
            (root / "_web", root / "_web" / workweb_target),
        )
        source, workweb = next(
            ((shared, ui) for shared, ui in candidates if all((ui / name).is_file() for name in entry_files)),
            (None, None),
        )
        if source is None or workweb is None:
            raise ValueError("WorkWeb 界面资源缺失")
        target = "_web" if self.target_name == "sdist" else "omni/web_assets"
        suffixes = {".html", ".js", ".css", ".svg", ".woff", ".woff2", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp"}

        def include(path, relative):
            boundary = root if path.is_relative_to(root) else root.parent
            if (
                not path.is_file()
                or path.is_symlink()
                or any(p.is_symlink() or p.is_junction() for p in path.parents if p.is_relative_to(boundary))
            ):
                raise ValueError(f"界面资源缺失或为链接：{relative}")
            build_data["force_include"][str(path)] = f"{target}/{relative}"

        for name in public:
            include(source / name, name)
        for path in workweb.rglob("*"):
            relative = path.relative_to(workweb)
            if (
                "node_modules" not in relative.parts
                and path.is_file()
                and (path.suffix.lower() in suffixes or relative.as_posix() in entry_files)
            ):
                include(path, (workweb_target / relative).as_posix())
