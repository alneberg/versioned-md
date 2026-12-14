"""Create a new documentation repository from the versioned-md template."""

import logging
import sys
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

import versioned_md

log = logging.getLogger(__name__)


def _add_derived_names(ctx: dict) -> None:
    """Add the names derived from ctx["name"].

    repo_name is the folder and GitHub repository name: the name as given, with
    spaces as dashes (as GitHub does). package_name is the site's npm package
    name, which npm requires to be lowercase.
    """
    ctx["repo_name"] = ctx["name"].strip().replace(" ", "-")
    ctx["package_name"] = ctx["repo_name"].lower().replace("_", "-")


def _normalize_framework(framework: str | None) -> str:
    """Normalise a framework choice ('none'/'' → '', lowercase, stripped)."""
    fw = (framework or "").strip().lower()
    return "" if fw == "none" else fw


# Static documentation frameworks that can be scaffolded by `create`.
SUPPORTED_FRAMEWORKS = ("starlight",)


def _is_binary_file(p: Path) -> bool:
    """Check if a file is binary."""
    try:
        p.read_text(encoding="utf-8")
        return False
    except (UnicodeDecodeError, ValueError):
        return True


def render_template(template_dir: Path, outdir: Path, context: dict, force: bool) -> None:
    """Render the embedded template into outdir.

    Args:
        template_dir: Path to versioned_md/templates/
        outdir: Path where the new repo will be created
        context: Dict of Jinja2 variables
        force: Whether to overwrite existing files
    """
    outdir.mkdir(parents=True, exist_ok=True)

    # Build Jinja2 environment
    env = Environment(loader=FileSystemLoader(str(template_dir)), keep_trailing_newline=True)

    template_files = list(template_dir.rglob("*"))

    for template_file in template_files:
        if template_file.is_dir():
            continue

        src_rel_path = template_file.relative_to(template_dir)

        # Framework scaffolding lives under framework/<name>/ and is only
        # rendered when that framework is selected; files are mapped to the
        # root of the new repository.
        rel_path = src_rel_path
        if src_rel_path.parts[0] == "framework":
            framework_name = src_rel_path.parts[1] if len(src_rel_path.parts) > 1 else ""
            if context.get("framework", "") != framework_name:
                continue
            rel_path = Path(*src_rel_path.parts[2:])

        out_path = outdir / rel_path

        # Skip Python and linter caches and temp files
        if any(s in str(template_file) for s in [".pyc", "__pycache__", ".pyo", ".pyd", ".ruff_cache"]):
            continue

        # Skip files that should only exist in nf-core org repos
        org = context.get("org", "")
        if org != "nf-core" and "nf-core" in str(rel_path).lower():
            continue

        # Create parent directories
        out_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            # Check if binary
            if _is_binary_file(template_file):
                if out_path.exists() and not force:
                    continue
                import shutil

                shutil.copy2(template_file, out_path)
                continue

            # Render with Jinja2
            j_template = env.get_template(str(src_rel_path))
            rendered = j_template.render(context)

            # Check if would overwrite and force is not set
            if out_path.exists() and not force:
                log.error(f"File already exists: {out_path}")
                raise ValueError(f"File already exists: {out_path}")

            out_path.write_text(rendered, encoding="utf-8")

        except Exception as exc:
            if "already exists" in str(exc) and not force:
                raise
            log.debug(f"Could not render {rel_path}: {exc}, copying as-is")
            import shutil

            try:
                shutil.copy2(template_file, out_path)
            except Exception:
                pass


def _git_init(outdir: Path) -> bool:
    """Initialise git repo and create main + TEMPLATE branches."""
    import git

    try:
        repo = git.Repo.init(outdir)
        if repo.head.is_valid():
            log.error(f"{outdir} is already a git repository with commits. Use an empty repository.")
            return False
        # Works for a new repository and for an empty one cloned from GitHub
        repo.git.symbolic_ref("HEAD", "refs/heads/main")
        repo.git.add(A=True)
        repo.index.commit("[versioned-md] initial documentation repository")

        # Create the TEMPLATE branch (same content as main)
        repo.git.checkout("main")
        repo.git.checkout(["-b", "TEMPLATE"])

        # Go back to main
        repo.git.checkout("main")

        log.info("Created branches: main, TEMPLATE")
        log.info("Done. Push it to GitHub:")
        log.info(f"  cd {outdir}")
        if "origin" not in [remote.name for remote in repo.remotes]:
            log.info(f"  git remote add origin git@github.com:USERNAME/{outdir.name}.git")
        log.info("  git push -u origin main TEMPLATE")
        return True

    except git.GitCommandError as e:
        log.error(f"Failed to initialise git: {e}")
        return False


class CreateApplication:
    """Application object for 'versioned-md create'."""

    def __init__(
        self,
        name: str = "",
        description: str = "",
        author: str = "",
        org: str = "",
        outdir: str = ".",
        config_file: str | None = None,
        force: bool = False,
        no_git: bool = False,
        framework: str = "",
    ):
        self.name = name
        self.description = description
        self.author = author
        self.org = org
        self.outdir = outdir or "."
        self.config_file = config_file
        self.force = force
        self.no_git = no_git
        self.framework = _normalize_framework(framework)

    def run(self, is_interactive: bool = False) -> int:
        """Run the create application. Returns exit code."""
        # Gather context
        ctx = {
            "name": self.name,
            "description": self.description,
            "org": self.org,
            "author": self.author,
        }

        if is_interactive:
            ctx["name"] = self.name or self._prompt("Repository name")
            ctx["description"] = self.description or self._prompt("Description", "Documentation repository")
            ctx["author"] = self.author or self._prompt("Author or organisation name (used in LICENSE)")
            ctx["org"] = self.org or ctx["author"]
            if not self.framework:
                frameworks = ", ".join(SUPPORTED_FRAMEWORKS)
                fw = self._prompt(f"Static documentation framework (none, {frameworks})", "none")
                self.framework = _normalize_framework(fw)
        ctx["framework"] = self.framework

        context = self._load_config(ctx)

        framework = context.get("framework", "")
        if framework not in ("",) + SUPPORTED_FRAMEWORKS:
            log.error(f"Unknown framework '{framework}'. Supported: none, {', '.join(SUPPORTED_FRAMEWORKS)}.")
            return 1
        context["framework"] = framework

        # An existing directory is fine if it is empty, or only holds an empty
        # git repository (e.g. a new repository cloned from GitHub)
        outdir = Path(self.outdir) / context["repo_name"]
        existing = [p for p in outdir.iterdir() if p.name != ".git"] if outdir.exists() else []
        if existing and not self.force:
            log.error(f"Output directory already exists and is not empty: {outdir}")
            log.info("Use --force to overwrite.")
            return 1
        outdir.mkdir(parents=True, exist_ok=True)

        # Render template
        template_dir = Path(versioned_md.__file__).parent / "templates"
        log.info(f"Rendering template from {template_dir}")
        render_template(template_dir, outdir, context, self.force)

        # Git init
        if not self.no_git:
            log.info(f"Initialising git repository in {outdir}")
            if not _git_init(outdir):
                return 1
        else:
            log.info(f"Repo created at {outdir} (no git)")

        log.info("Done.")
        return 0

    def _load_config(self, ctx: dict) -> dict:
        """Load config from file if provided, filling in missing values."""
        if not self.config_file:
            # Compute derived values for non-config case
            name = ctx["name"]
            if not name:
                log.error("No repository name provided")
                sys.exit(1)
            _add_derived_names(ctx)
            if not ctx["description"]:
                ctx["description"] = f"Documentation for {name}"
            ctx["framework"] = _normalize_framework(ctx.get("framework", ""))
            return ctx

        config_path = Path(self.config_file)
        try:
            config_data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            template_config = config_data.get("template", {})
        except Exception as exc:
            log.error(f"Failed to load config: {exc}")
            sys.exit(1)

        result = {
            "name": ctx["name"] or template_config.get("name", ""),
            "description": ctx["description"] or template_config.get("description", ""),
            "org": ctx["org"] or template_config.get("org", ""),
            "author": ctx["author"] or template_config.get("author", ""),
            "framework": _normalize_framework(ctx.get("framework") or template_config.get("framework", "")),
        }

        if not result["name"]:
            log.error("No repository name provided")
            sys.exit(1)
        if not result["description"]:
            result["description"] = f"Documentation for {result['name']}"

        _add_derived_names(result)

        return result

    def _prompt(self, message: str, default: str = "") -> str:
        """Interactive prompt helper."""
        if default:
            prompt = f"{message} [{default}]: "
        else:
            prompt = f"{message}: "
        value = input(prompt).strip()
        return value or default
