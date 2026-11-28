import re
from pathlib import Path

from installer.common import get_system_memory_info
from installer.logger import get_logger

_MEM_ARG_RE = re.compile(r"([0-9]+)\s*([kmgKMG])")


def compute_gradle_jvmargs(total_ram_gib: float | None = None) -> str:
    """Compute RAM-aware org.gradle.jvmargs that never exhaust system physical memory."""
    if total_ram_gib is None:
        total_ram_gib = get_system_memory_info()["total_gib"]

    if total_ram_gib <= 0:
        # Conservative fallback when memory cannot be queried
        return (
            "-Xmx2G -XX:MaxMetaspaceSize=1G -XX:ReservedCodeCacheSize=256m "
            "-XX:+HeapDumpOnOutOfMemoryError -Dfile.encoding=UTF-8"
        )
    if total_ram_gib <= 2.5:
        return (
            "-Xmx1G -XX:MaxMetaspaceSize=512m -XX:ReservedCodeCacheSize=128m "
            "-XX:+HeapDumpOnOutOfMemoryError -Dfile.encoding=UTF-8"
        )
    if total_ram_gib <= 4.5:
        return (
            "-Xmx1536m -XX:MaxMetaspaceSize=512m -XX:ReservedCodeCacheSize=192m "
            "-XX:+HeapDumpOnOutOfMemoryError -Dfile.encoding=UTF-8"
        )
    if total_ram_gib <= 9.0:
        return (
            "-Xmx2G -XX:MaxMetaspaceSize=1G -XX:ReservedCodeCacheSize=256m "
            "-XX:+HeapDumpOnOutOfMemoryError -Dfile.encoding=UTF-8"
        )
    if total_ram_gib <= 13.0:
        return (
            "-Xmx3G -XX:MaxMetaspaceSize=1G -XX:ReservedCodeCacheSize=384m "
            "-XX:+HeapDumpOnOutOfMemoryError -Dfile.encoding=UTF-8"
        )
    if total_ram_gib <= 20.0:
        return (
            "-Xmx4G -XX:MaxMetaspaceSize=1536m -XX:ReservedCodeCacheSize=512m "
            "-XX:+HeapDumpOnOutOfMemoryError -Dfile.encoding=UTF-8"
        )
    return (
        "-Xmx6G -XX:MaxMetaspaceSize=2G -XX:ReservedCodeCacheSize=512m "
        "-XX:+HeapDumpOnOutOfMemoryError -Dfile.encoding=UTF-8"
    )


def parse_jvm_size_mb(jvmargs: str, flag_prefix: str = "-Xmx") -> int | None:
    """Extract memory size in MiB for a JVM flag such as -Xmx or -XX:MaxMetaspaceSize=."""
    pattern = re.compile(re.escape(flag_prefix) + r"([0-9]+)\s*([kmgKMG])")
    match = pattern.search(jvmargs)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if unit == "g":
        return amount * 1024
    if unit == "m":
        return amount
    if unit == "k":
        return max(1, amount // 1024)
    return None


def is_jvmargs_safe_for_ram(jvmargs: str, total_ram_gib: float) -> tuple[bool, str]:
    """Verify that existing org.gradle.jvmargs does not allocate excessive heap for this machine."""
    if not jvmargs.strip():
        return False, "org.gradle.jvmargs is empty"

    if total_ram_gib <= 0:
        return True, "System RAM unknown; keeping existing org.gradle.jvmargs"

    total_mb = int(total_ram_gib * 1024)
    xmx_mb = parse_jvm_size_mb(jvmargs, "-Xmx")
    if xmx_mb is None:
        return False, "org.gradle.jvmargs does not specify -Xmx"

    # Never allow Gradle heap to consume >= 50% of total physical RAM (e.g. -Xmx8G on 8 GB RAM)
    safe_limit_mb = max(1024, int(total_mb * 0.45))
    if xmx_mb > safe_limit_mb:
        return (
            False,
            f"Existing Gradle heap (-Xmx{xmx_mb}m) exceeds safe limit ({safe_limit_mb}m) for {total_ram_gib:.1f} GiB RAM",
        )

    meta_mb = parse_jvm_size_mb(jvmargs, "-XX:MaxMetaspaceSize=")
    if meta_mb is not None and (xmx_mb + meta_mb) > int(total_mb * 0.70):
        return (
            False,
            f"Existing Gradle heap + metaspace ({xmx_mb + meta_mb}m) is too large for {total_ram_gib:.1f} GiB RAM",
        )

    return True, f"Existing Gradle heap (-Xmx{xmx_mb}m) is safe for {total_ram_gib:.1f} GiB RAM"


def configure_gradle_properties(
    properties_path: Path,
    total_ram_gib: float | None = None,
) -> dict:
    """Safely configure RAM-aware org.gradle.jvmargs while preserving unrelated properties."""
    if total_ram_gib is None:
        total_ram_gib = get_system_memory_info()["total_gib"]

    recommended = compute_gradle_jvmargs(total_ram_gib)
    logger = get_logger()
    properties_path.parent.mkdir(parents=True, exist_ok=True)

    existing_lines: list[str] = []
    existing_jvmargs = None
    jvmargs_line_idx = None

    if properties_path.is_file():
        existing_lines = properties_path.read_text(encoding="utf-8", errors="replace").splitlines()
        for idx, line in enumerate(existing_lines):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("!"):
                continue
            if "=" in stripped:
                key, value = stripped.split("=", 1)
                if key.strip() == "org.gradle.jvmargs":
                    existing_jvmargs = value.strip()
                    jvmargs_line_idx = idx
                    break

    if existing_jvmargs is not None:
        safe, reason = is_jvmargs_safe_for_ram(existing_jvmargs, total_ram_gib)
        if safe:
            logger.info("Preserving %s org.gradle.jvmargs (%s)", properties_path, reason)
            return {
                "path": str(properties_path),
                "action": "preserved",
                "jvmargs": existing_jvmargs,
                "reason": reason,
            }

        updated_lines = list(existing_lines)
        updated_lines[jvmargs_line_idx] = f"org.gradle.jvmargs={recommended}"
        properties_path.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
        logger.info("Updated unsafe org.gradle.jvmargs in %s: %s", properties_path, reason)
        return {
            "path": str(properties_path),
            "action": "updated",
            "previous_jvmargs": existing_jvmargs,
            "jvmargs": recommended,
            "reason": reason,
        }

    updated_lines = list(existing_lines)
    if updated_lines and updated_lines[-1].strip():
        updated_lines.append("")
    updated_lines.append("# Configured by Flutter Installer based on available system RAM")
    updated_lines.append(f"org.gradle.jvmargs={recommended}")
    properties_path.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
    logger.info("Added RAM-aware org.gradle.jvmargs to %s", properties_path)
    return {
        "path": str(properties_path),
        "action": "added",
        "jvmargs": recommended,
        "reason": f"Configured for {total_ram_gib:.1f} GiB RAM",
    }
