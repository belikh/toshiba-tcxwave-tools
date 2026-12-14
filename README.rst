.. raw:: html

   <p align="right">
     <picture>
       <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/belikh/design/latest/packages/graphics/logo/jupiter-logo-dark.svg">
       <img alt="jupiter.au" src="https://raw.githubusercontent.com/belikh/design/latest/packages/graphics/logo/jupiter-logo-light.svg" width="260">
     </picture>
   </p>

   <h1>toshiba-tcxwave-tools</h1>

.. meta::
   :description: Linux userspace tools, kernel platform driver, udev rules, systemd units, NixOS module, and hardware reference for the Toshiba TCxWave 6140-E45 POS terminal.

Linux userspace tools, kernel platform driver, udev rules, systemd units, NixOS module, and hardware documentation for the Toshiba TCxWave 6140-E45 point-of-sale terminal. The ``tcxwave-ctl`` CLI has zero runtime dependencies outside the Python standard library and defaults every mutating command to dry-run mode until ``--write`` is passed.

`Install`_ · `Use`_ · `Components`_ · `Develop`_ · `Documentation <docs/README.md>`_

|

.. raw:: html

   <p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-dark.svg"><img alt="" src="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-light.svg" width="50%"></picture></p>

Install
-------

Install the Python package and udev rules on a TCxWave 6140-E45 running Linux, or import the Nix flake module directly on NixOS.

.. code-block:: sh

   python3 -m pip install .
   sudo install -m 0644 udev/99-toshiba-tcxwave.rules /etc/udev/rules.d/
   sudo udevadm control --reload-rules && sudo udevadm trigger

For the optional Linux kernel backlight and CMOS platform driver:

.. code-block:: sh

   make -C kernel
   sudo install -m 0644 systemd/modprobe.d/tcxwave-nct6775.conf /etc/modprobe.d/

On NixOS, import ``nixosModules.default`` from ``flake.nix`` and enable ``services.tcxwave``. See the `installation guide <docs/start/install.md>`_ for DKMS, systemd units, and NixOS options.

.. raw:: html

   <table>
     <tr align="left"><th>Warning</th></tr>
     <tr><td>

The customer display USB device (``0f66:4500``) exposes a firmware-upgrade HID interface (``If 3``, ``Usage 0xA000``). Every tool in this repository refuses to open ``Usage 0xA000``, blocks the ``0x00 0x40`` reset opcode, blocks EEPROM password slots ``0x0500..0x0587``, and keeps ``If 3`` restricted to ``0600 root:root`` in udev.

.. raw:: html

   </td></tr>
   </table>

|

Use
---

Run read-only probes first, then pass ``--write`` to apply live changes. Add ``--json`` before any subcommand for structured output.

.. code-block:: sh

   tcxwave-ctl status
   tcxwave-ctl rapl unlock --pl1 15 --pl2 25 --write
   tcxwave-ctl hwm backlight-set --level 7 --write
   tcxwave-ctl cp led status --mode on --level 6 --write
   tcxwave-ctl display write "LINE ONE" "LINE TWO" --write
   tcxwave-ctl msr info --test
   tcxwave-ctl vpd

.. |icon-pulse-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/pulse-light.svg#gh-light-mode-only
   :width: 20
.. |icon-pulse-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/pulse-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-bolt-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/bolt-light.svg#gh-light-mode-only
   :width: 20
.. |icon-bolt-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/bolt-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-thermometer-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/thermometer-light.svg#gh-light-mode-only
   :width: 20
.. |icon-thermometer-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/thermometer-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-sliders-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/sliders-light.svg#gh-light-mode-only
   :width: 20
.. |icon-sliders-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/sliders-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-monitor-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/monitor-light.svg#gh-light-mode-only
   :width: 20
.. |icon-monitor-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/monitor-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-card-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/card-light.svg#gh-light-mode-only
   :width: 20
.. |icon-card-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/card-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-database-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/database-light.svg#gh-light-mode-only
   :width: 20
.. |icon-database-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/database-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-cpu-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/cpu-light.svg#gh-light-mode-only
   :width: 20
.. |icon-cpu-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/cpu-dark.svg#gh-dark-mode-only
   :width: 20

.. list-table::
   :header-rows: 1

   * - Command
     - Hardware target
     - Purpose
   * - |icon-pulse-l| |icon-pulse-d| ``status``
     - All subsystems
     - Read ATmega168P, NCT6793D, RAPL, WMI, LCD, and MSR state in one report.
   * - |icon-bolt-l| |icon-bolt-d| ``rapl``
     - Intel RAPL ``0x610`` / ``powercap``
     - Inspect or raise the BIOS 8 W / 12 W package power throttle up to 15 W / 25 W.
   * - |icon-thermometer-l| |icon-thermometer-d| ``hwm``
     - Nuvoton NCT6793D (``0x0A25``)
     - Read SmartFan IV curves, PECI temperatures, CMOS bytes, and control both PWM backlights.
   * - |icon-sliders-l| |icon-sliders-d| ``cp``
     - ATmega168P (SMBus ``0x20``)
     - Read firmware version, power-on hours, QTouch state, and set front-panel LEDs and buttons.
   * - |icon-monitor-l| |icon-monitor-d| ``display``
     - ``0f66:4500`` ``If 2`` (``hidraw``)
     - Write 2x20 text, select code pages, upload 5x8 CGRAM glyphs, scroll text, and run keepalive.
   * - |icon-card-l| |icon-card-d| ``msr``
     - ``0f66:4500`` ``If 1`` (``hidraw``)
     - Query 3-track magnetic stripe reader status, run self-test, and decode ``HIDIOCGFEATURE`` info.
   * - |icon-database-l| |icon-database-d| ``vpd`` / ``wmi``
     - SMBus ``0x54`` / ACPI WMI
     - Decode VPD (serial and UUID redacted by default), ``DS0001`` BMOF, and 98 BIOS settings.
   * - |icon-cpu-l| |icon-cpu-d| ``bios``
     - Offline SPI image
     - Inspect Intel IFD regions, 6-entry FIT tables, and verified ``Setup`` UEFI variable offsets.

|

Components
----------

.. |icon-terminal-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/terminal-light.svg#gh-light-mode-only
   :width: 20
.. |icon-terminal-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/terminal-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-code-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/code-light.svg#gh-light-mode-only
   :width: 20
.. |icon-code-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/code-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-shield-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/shield-light.svg#gh-light-mode-only
   :width: 20
.. |icon-shield-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/shield-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-settings-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/settings-light.svg#gh-light-mode-only
   :width: 20
.. |icon-settings-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/settings-dark.svg#gh-dark-mode-only
   :width: 20
.. |icon-book-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/book-light.svg#gh-light-mode-only
   :width: 20
.. |icon-book-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/book-dark.svg#gh-dark-mode-only
   :width: 20

.. list-table::
   :header-rows: 1

   * - Path
     - Contents
   * - |icon-terminal-l| |icon-terminal-d| ``src/tcxwave_tools/``
     - Pure-Python package providing ``tcxwave-ctl`` and ``tcxwave-display``.
   * - |icon-code-l| |icon-code-d| ``kernel/``
     - DMI-matched ``tcxwave_platform`` Linux kernel driver (dual backlight devices and CMOS sysfs) with ``Makefile`` and ``dkms.conf``.
   * - |icon-shield-l| |icon-shield-d| ``udev/``
     - ``99-toshiba-tcxwave.rules`` granting non-root access to MSR (``If 1``) and LCD (``If 2``) while locking ``If 3`` to root.
   * - |icon-settings-l| |icon-settings-d| ``systemd/`` and ``nix/``
     - Units for RAPL unlock and display keepalive, ``nct6775`` modprobe config, and the ``services.tcxwave`` NixOS module.
   * - |icon-book-l| |icon-book-d| ``docs-src/`` and ``docs/``
     - Complete hardware, BIOS, SMBus, HID, ACPI/WMI, and software reference built with ``jupiter-docs``.

|

Develop
-------

Run the unit test suite, compile-check the kernel module, and validate the documentation locally before opening a pull request.

.. code-block:: sh

   python3 -m pip install --no-deps -e .
   pytest -v
   make -C kernel
   npx jupiter-docs check --strict
   npx jupiter-docs build --check
   npx jupiter-docs voice --strict README.rst

Hardware write paths and live probes were verified on a Toshiba TCxWave 6140-E45 running Linux; the kernel module is compile-checked against Linux 6.8 to 7.3 headers.

|

Licence
-------

MIT Licence. See `LICENSE <LICENSE>`_.

|

.. raw:: html

   <p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-dark.svg"><img alt="" src="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-light.svg" width="50%"></picture></p>

   <p align="right"><sub>jupiter.au</sub></p>
