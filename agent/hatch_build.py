"""把 WorkWeb 和兼容工作台资源一次性收录到发行包。"""

from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class WebAssetsHook(BuildHookInterface):
    def initialize(self, version, build_data):
        root = Path(self.root)
        candidates = (root.parent / "web", root / "_web", root / "src/omni/channels/web_static")
        source = next((path for path in candidates if (path / "index.html").is_file()), None)
        if source is None or source.is_symlink() or source.is_junction():
            raise ValueError("完整的界面源码缺失或为链接，拒绝构建不完整发行包")
        workweb_target = Path("ui/workweb")
        bundled_workweb = source / workweb_target
        workweb = bundled_workweb if bundled_workweb.is_dir() else root.parent / "WorkWeb" / "ui"
        if (
            workweb.is_symlink()
            or workweb.is_junction()
            or not (workweb / "index.html").is_file()
            or not (workweb / "feature-directory.json").is_file()
        ):
            raise ValueError("WorkWeb 界面资源缺失或为链接")
        target = "_web" if self.target_name == "sdist" else "omni/web_assets"
        assets = [(source, Path())]
        if workweb != bundled_workweb:
            assets.append((workweb, workweb_target))
        suffixes = {".html", ".js", ".css", ".svg", ".woff", ".woff2", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp"}
        for directory, prefix in assets:
            for path in directory.rglob("*"):
                relative = prefix / path.relative_to(directory)
                if "node_modules" in relative.parts or (
                    path.suffix.lower() not in suffixes and relative != workweb_target / "feature-directory.json"
                ):
                    continue
                if path.is_symlink() or any(
                    p.is_symlink() or p.is_junction() for p in path.parents if p.is_relative_to(directory)
                ):
                    raise ValueError("界面资源不能包含链接")
                if path.is_file():
                    build_data["force_include"][str(path)] = f"{target}/{relative.as_posix()}"
