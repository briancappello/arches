"""Entry point for the Arches installer."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from arches_installer.core.platform import PlatformConfig
from arches_installer.core.template import InstallTemplate
from arches_installer.core.provider import (
    ProviderConfig,
    resolve_install_provider,
    resolve_provider,
)

AUTO_INSTALL_PATH = Path("/root/auto-install.toml")

# Written by scripts/stage-repo-key.sh into TEST-ONLY ISOs: their
# arches-local is signed by a throwaway key, not the YubiKey key.
TEST_BUILD_MARKER = Path("/opt/arches/TEST-BUILD")


def _is_qemu_vm() -> bool:
    """True only inside a QEMU/KVM virtual machine (systemd-detect-virt + DMI)."""
    import subprocess

    try:
        virt = subprocess.run(
            ["systemd-detect-virt", "--vm"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False
    try:
        vendor = Path("/sys/class/dmi/id/sys_vendor").read_text().strip()
    except OSError:
        vendor = ""
    return virt in ("qemu", "kvm") and vendor == "QEMU"


def refuse_test_build_on_hardware() -> str | None:
    """Return why a TEST-ONLY ISO must not install here, or None."""
    if not TEST_BUILD_MARKER.exists():
        return None
    if _is_qemu_vm():
        return None
    return (
        "This is a TEST-ONLY Arches ISO: its packages are signed by a "
        "throwaway key, not the arches-local key. It installs only in a "
        "QEMU/KVM virtual machine. Build a normal ISO for real hardware."
    )


def _kernel_cmdline_has(param: str) -> bool:
    """Check if a parameter is present in the kernel command line."""
    try:
        cmdline = Path("/proc/cmdline").read_text()
        return param in cmdline.split()
    except OSError:
        return False


def _print_dry_run_summary(
    *,
    title: str,
    platform: PlatformConfig,
    template: InstallTemplate,
    hostname: str,
    username: str,
    extra_lines: list[str] | None = None,
    provider: ProviderConfig | None = None,
) -> None:
    """Print a dry-run configuration summary (shared by --auto and --host)."""
    print(f"== {title} ==")
    print(f"  Platform:    {platform.name} ({platform.arch})")
    provider = provider or resolve_provider(platform)
    print(f"  Provider:    {provider.id}")
    print(f"  Kernel:      {provider.kernel.package}")
    print("  Channel:     stable (installation provenance only)")
    print(
        "  Support:     "
        + (
            "x86 UEFI Btrfs, fresh standard layout, QEMU virtio display only; Task 7 acceptance pending"
            if provider.id == "omarchy"
            else "platform/provider restrictions apply"
        )
    )
    print(
        "  Inputs:      "
        + (
            "complete authenticated staged snapshot required; no online acquisition or live fallback"
            if provider.id in ("arch", "omarchy")
            else "matching legacy media cache or selected repositories"
        )
    )
    print(f"  Bootloader:  {platform.bootloader.type}")
    if extra_lines:
        for line in extra_lines:
            print(line)
    print(f"  Template:    {template.name}")
    print(f"  Hostname:    {hostname}")
    print(f"  User:        {username}")


def main() -> int:
    """Parse args and launch either TUI or auto-install mode."""
    parser = argparse.ArgumentParser(
        prog="arches-install",
        description="Arches — custom installer",
    )
    parser.add_argument(
        "--auto",
        metavar="CONFIG",
        type=Path,
        help="Run unattended install from a TOML config file (no TUI)",
    )
    parser.add_argument(
        "--host",
        metavar="CONFIG",
        type=Path,
        help="Run host-install from a TOML config (install into btrfs subvolumes)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate config and print plan without executing (--auto/--host only)",
    )
    parser.add_argument(
        "--platform",
        metavar="PATH",
        type=Path,
        help="Path to platform.toml (default: /opt/arches/platform/platform.toml)",
    )
    parser.add_argument(
        "--provider", metavar="ID", help="Select the build-staged target provider (M1)"
    )
    args = parser.parse_args()

    # Require root for all modes except --dry-run
    if not args.dry_run and os.geteuid() != 0:
        print(
            "ERROR: arches-install must be run as root.\n"
            "       Use: sudo arches-install",
            file=sys.stderr,
        )
        return 1

    refusal = refuse_test_build_on_hardware()
    if refusal and not args.dry_run:
        print(f"ERROR: {refusal}", file=sys.stderr)
        return 1

    # --host flag: host-install mode (install into subvolumes on existing system)
    if args.host:
        return _run_host(
            args.host,
            platform_path=args.platform,
            dry_run=args.dry_run,
            provider_id=args.provider,
        )

    # Explicit --auto flag takes priority — fail hard on errors
    if args.auto:
        return _run_auto(
            args.auto,
            platform_path=args.platform,
            dry_run=args.dry_run,
            provider_id=args.provider,
        )

    # Auto-detect config baked into the ISO at /root/auto-install.toml.
    # Only auto-installs when the kernel cmdline includes arches.autoinstall=1
    # (set by the "Auto Install" and "Graphical Auto Install" boot entries).
    # The "Graphical Live" and "Framebuffer Installer" entries omit this flag
    # so the user gets the interactive TUI instead.
    if (
        AUTO_INSTALL_PATH.exists()
        and not args.dry_run
        and _kernel_cmdline_has("arches.autoinstall=1")
    ):
        return _run_auto(
            AUTO_INSTALL_PATH,
            platform_path=args.platform,
            dry_run=False,
            provider_id=args.provider,
        )

    return _run_tui(platform_path=args.platform, provider_id=args.provider)


def _load_platform(platform_path: Path | None):
    """Load platform config from explicit path or ISO default."""
    from arches_installer.core.platform import load_platform, load_platform_from_iso

    if platform_path:
        return load_platform(platform_path)
    return load_platform_from_iso()


def _run_tui(
    *, platform_path: Path | None = None, provider_id: str | None = None
) -> int:
    """Launch the interactive Textual TUI."""
    from arches_installer.tui.app import ArchesApp

    try:
        platform = _load_platform(platform_path)
        provider, inputs = resolve_install_provider(platform, provider_id)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    app = ArchesApp(platform=platform, provider=provider, inputs=inputs)
    app.run()
    return 1 if app.install_started and not app.install_success else 0


def _run_auto(
    config_path: Path,
    *,
    platform_path: Path | None = None,
    dry_run: bool = False,
    fallback_to_tui: bool = False,
    provider_id: str | None = None,
) -> int:
    """Run unattended install from a TOML config file.

    The install runs inside the TUI progress screen — same code path
    as interactive install. When *fallback_to_tui* is True (ISO auto-detect),
    errors return non-zero so the caller can fall through to interactive mode.
    """
    from arches_installer.core.auto import AutoInstallConfig
    from arches_installer.core.disk import detect_single_disk

    if not config_path.exists():
        print(f"ERROR: Config file not found: {config_path}", file=sys.stderr)
        return 1

    try:
        platform = _load_platform(platform_path)
    except Exception as e:
        print(f"ERROR: Failed to load platform config: {e}", file=sys.stderr)
        return 1

    try:
        config = AutoInstallConfig.from_file(config_path)
        provider, inputs = resolve_install_provider(
            platform, provider_id, config.provider_id
        )
        if config.template.providers and provider.id not in config.template.providers:
            raise ValueError("Template/provider mismatch")
        if provider.id == "arch":
            raise ValueError(
                "Stock Arch boot integration is unproven; no runnable template enabled"
            )
    except Exception as e:
        _auto_install_error(f"Invalid config: {e}", fallback_to_tui)
        return 1

    if dry_run:
        dl = config.disk_layout
        extra = [
            f"  Disk layout: {dl.name}",
            f"  Snapshots:   {platform.bootloader.snapshot_boot}",
            "  Device:      (auto-detect at install time)",
        ]
        _print_dry_run_summary(
            title="Arches Auto Install (dry run)",
            platform=platform,
            template=config.template,
            hostname=config.hostname,
            username=config.username,
            extra_lines=extra,
            provider=provider,
        )
        print(f"  Reboot:      {config.reboot}")
        print(f"  Shutdown:    {config.shutdown}")
        print(f"  Packages:    {len(config.template.install.all_packages)}")
        print(f"  Services:    {len(config.template.services)}")
        # Show partition summary from disk layout
        for i, part in enumerate(dl.partitions):
            fs = part.filesystem or "raw"
            mp = part.mount_point or "(none)"
            print(f"  Partition {i + 1}: {fs}  {part.size}  -> {mp}")
            for sv in part.subvolumes:
                print(f"    Subvol: {sv.name} -> {sv.mount_point or '(none)'}")
        if config.template.ansible.firstboot_roles:
            print(
                f"  Ansible (1st boot):  {', '.join(config.template.ansible.firstboot_roles)}"
            )
        if provider.hardware_detection.enabled:
            print(f"  HW detect:   {provider.hardware_detection.tool}")
        if config.wifi:
            print(f"  WiFi:        {config.wifi.ssid}")
        if config.wired:
            print(f"  Static IP:   {config.wired.interface} → {config.wired.static_ip}")
        from arches_installer.tui.confirm import ssh_keys_summary

        print(ssh_keys_summary(config.ssh_authorized_keys), end="")
        print("")
        print("Dry run complete. No changes made.")
        return 0

    # Connect to network if configured (before disk detection / install)
    if config.wifi or config.wired:
        from arches_installer.core.network import (
            StaticIPConfig,
            connect_ethernet_static,
            connect_wifi,
        )

        if config.wifi:
            print(f"Connecting to WiFi: {config.wifi.ssid}...")
            static = None
            if config.wifi.static_ip and config.wifi.gateway:
                static = StaticIPConfig(
                    ip_cidr=config.wifi.static_ip,
                    gateway=config.wifi.gateway,
                    dns=config.wifi.dns,
                )
            ok, err = connect_wifi(config.wifi.ssid, config.wifi.psk, static)
            if not ok:
                _auto_install_error(f"WiFi connection failed: {err}", fallback_to_tui)
                return 1
            print("  WiFi connected.")

        if config.wired:
            print(f"Configuring static IP on {config.wired.interface}...")
            static = StaticIPConfig(
                ip_cidr=config.wired.static_ip,
                gateway=config.wired.gateway,
                dns=config.wired.dns,
            )
            ok, err = connect_ethernet_static(config.wired.interface, static)
            if not ok:
                _auto_install_error(f"Wired connection failed: {err}", fallback_to_tui)
                return 1
            print("  Network configured.")

    # Auto-detect hardware for unattended installs. We do this BEFORE
    # disk resolution so the machine profile's [[disks]] overrides (if
    # any) participate in the layer stack: layout < machine < auto-install.
    from arches_installer.core.hardware import (
        detect_pci_ids,
        discover_machines,
        discover_quirks,
        get_dmi_info,
        match_quirks,
        resolve_hardware,
        suggest_machine,
    )

    try:
        pci_ids = detect_pci_ids()
        dmi = get_dmi_info()
        all_quirks = [] if provider.id == "omarchy" else discover_quirks()
        all_machines = [] if provider.id == "omarchy" else discover_machines()
        matched_quirks = match_quirks(all_quirks, pci_ids, dmi.chassis_type)
        suggested_machine = suggest_machine(all_machines, dmi)
        hw_config = resolve_hardware(suggested_machine, matched_quirks, all_quirks)
        if hw_config.machine:
            print(f"  Hardware:    {hw_config.machine.name}")
        if hw_config.quirks:
            print(f"  Quirks:      {', '.join(q.name for q in hw_config.quirks)}")
    except Exception:
        hw_config = None

    # Resolve disk roles. The layered descriptor stack is:
    #   layout's [[disks]] (default) < machine profile (per-host) < auto-install (per-install).
    # For backward compat: if the layout has no [[disks]] block AND
    # neither machine nor auto-install supplied overrides, we fall
    # through to the legacy single-disk detection path so basic.toml
    # still works on simple single-disk hosts.
    from arches_installer.core.disk import detect_block_devices
    from arches_installer.core.disk_layout import (
        DiskRoleResolutionError,
        resolve_disk_roles,
    )

    resolved_roles = None
    primary_disk_path = ""

    machine_disks = (
        hw_config.disk_role_overrides() if hw_config is not None else []
    )
    auto_disks = list(config.disks) if config.disks else []
    layout_has_disks = config.disk_layout.has_explicit_disks()

    use_role_resolver = layout_has_disks or bool(machine_disks) or bool(auto_disks)

    if use_role_resolver:
        try:
            candidates = detect_block_devices()
            resolved_roles = resolve_disk_roles(
                config.disk_layout,
                candidates,
                machine_disks=machine_disks,
                auto_install_disks=auto_disks,
            )
            for role_name, devs in resolved_roles.assignments.items():
                print(
                    f"  Disk role:   {role_name} -> "
                    f"{', '.join(d.path for d in devs)}"
                )
            # The bootloader still wants a single "primary" device for
            # legacy code paths. Pick the device backing the root role
            # (or DEFAULT_DISK_ROLE for the implicit single-disk case).
            for role_name, parts in resolved_roles.assignments.items():
                # Prefer the role that hosts the / mount
                for p in config.disk_layout.partitions:
                    if p.mount_point == "/" and p.target_role == role_name:
                        primary_disk_path = parts[0].path
                        break
                if primary_disk_path:
                    break
            if not primary_disk_path:
                # Fall back to whichever role was assigned first.
                first_role = next(iter(resolved_roles.assignments))
                primary_disk_path = resolved_roles.assignments[first_role][0].path
        except DiskRoleResolutionError as e:
            _auto_install_error(f"Disk role resolution failed:\n{e}", fallback_to_tui)
            return 1
        except Exception as e:
            _auto_install_error(f"Disk detection failed: {e}", fallback_to_tui)
            return 1
    else:
        # Legacy single-disk path
        try:
            disk = detect_single_disk()
            primary_disk_path = disk.path
        except Exception as e:
            _auto_install_error(f"Disk detection failed: {e}", fallback_to_tui)
            return 1

    # Launch TUI with auto-install state pre-populated.
    # The app skips straight to the progress screen.
    from arches_installer.tui.app import ArchesApp

    app = ArchesApp(platform=platform, provider=provider, inputs=inputs)
    app.selected_device = primary_disk_path
    app.selected_template = config.template
    app.selected_layout = config.disk_layout
    app.partition_mode = "auto"
    app.hostname = config.hostname
    app.username = config.username
    app.password = config.password
    app.hardware_config = hw_config
    app.resolved_disk_roles = resolved_roles
    app.auto_install = True
    app.auto_shutdown = config.shutdown
    app.auto_reboot = config.reboot
    app.auto_install_failed_action = config.failed_action
    app.ansible_vars = config.ansible_vars or None
    app.ssh_authorized_keys = list(config.ssh_authorized_keys)
    app.tpm_pin = config.tpm_pin

    # When running under the test harness (virtio log port exists),
    # force shutdown on completion so the test script can detect success.
    if Path("/dev/virtio-ports/arches-log").exists():
        app.auto_shutdown = True
        app.auto_reboot = False

    app.run()

    # Check if install succeeded (set by progress screen)
    if getattr(app, "install_success", False):
        return 0

    if fallback_to_tui:
        print("\nFalling back to manual install...\n", file=sys.stderr)
    return 1


def _run_host(
    config_path: Path,
    *,
    platform_path: Path | None = None,
    dry_run: bool = False,
    provider_id: str | None = None,
) -> int:
    """Run host-install from a TOML config file."""
    from arches_installer.core.host_install import HostInstallConfig, run_host_install

    if not config_path.exists():
        print(f"ERROR: Config file not found: {config_path}", file=sys.stderr)
        return 1

    try:
        platform = _load_platform(platform_path)
    except Exception as e:
        print(f"ERROR: Failed to load platform config: {e}", file=sys.stderr)
        return 1

    try:
        config = HostInstallConfig.from_file(config_path)
        config.provider, config.inputs = resolve_install_provider(platform, provider_id, config.provider_id)
        if config.provider.id in ("omarchy", "arch"):
            raise ValueError(f"Provider {config.provider.id} host installation is unsupported")
        if config.template.providers and config.provider.id not in config.template.providers:
            raise ValueError("Template/provider mismatch")
    except Exception as e:
        print(f"ERROR: Invalid config: {e}", file=sys.stderr)
        return 1

    if dry_run:
        extra = [
            f"  Partition:   {config.partition}",
            f"  ESP:         {config.esp_partition}",
            f"  Mode:        {config.mode}",
        ]
        _print_dry_run_summary(
            title="Arches Host Install (dry run)",
            platform=platform,
            template=config.template,
            hostname=config.hostname,
            username=config.username,
            extra_lines=extra,
            provider=config.provider,
        )
        if config.mode == "alongside":
            print(
                f"  Subvolumes:  {config.subvol_prefix}, {config.subvol_prefix}-home, {config.subvol_prefix}-var"
            )
        else:
            print("  Subvolumes:  @, @home, @var (replace existing)")
        print(f"  GRUB entry:  {'yes (host)' if config.add_grub_entry else 'no'}")
        print(
            f"  Bootloader:  {'install in chroot' if config.install_bootloader else 'skip (host GRUB)'}"
        )
        print(f"  Packages:    {len(config.template.install.all_packages)}")
        print(f"  Services:    {len(config.template.services)}")
        if config.template.ansible.firstboot_roles:
            print(
                f"  Ansible:     {', '.join(config.template.ansible.firstboot_roles)}"
            )
        print("")
        print("Dry run complete. No changes made.")
        return 0

    return run_host_install(platform, config)


def _auto_install_error(msg: str, fallback_to_tui: bool) -> None:
    """Print an auto-install error, with fallback context if applicable."""
    print(f"ERROR: {msg}", file=sys.stderr)
    if fallback_to_tui:
        print("Falling back to manual install...\n", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
