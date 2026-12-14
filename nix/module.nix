{ self }:
{ config, lib, pkgs, ... }:

let
  cfg = config.services.tcxwave;
  pkg = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
in
{
  options.services.tcxwave = {
    enable = lib.mkEnableOption "Toshiba TCxWave 6140-E45 hardware tools and udev rules";

    loadKernelModules = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Load nct6775, i2c-i801, i2c-dev, and msr kernel modules at boot.";
    };

    raplUnlock = {
      enable = lib.mkEnableOption "Restore Intel RAPL PL1/PL2 power limits at boot";
      pl1Watts = lib.mkOption {
        type = lib.types.number;
        default = 15;
        description = "Sustained PL1 package power limit in watts (1..65).";
      };
      pl2Watts = lib.mkOption {
        type = lib.types.number;
        default = 25;
        description = "Short-term PL2 package power limit in watts (1..65).";
      };
    };

    displayKeepalive = {
      enable = lib.mkEnableOption "Run periodic CGRAM refresh keepalive for the 2x20 LCD";
      intervalSeconds = lib.mkOption {
        type = lib.types.number;
        default = 15;
        description = "Seconds between CGRAM refresh cycles (must be shorter than ~25-35 s PA15 reset).";
      };
      glyphConfig = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "Optional JSON file mapping CGRAM slots 0..7 to presets, 5x8 ASCII art, or hex.";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ pkg ];
    services.udev.packages = [ pkg ];

    boot.kernelModules = lib.mkIf cfg.loadKernelModules [
      "nct6775"
      "i2c-i801"
      "i2c-dev"
      "msr"
    ];

    systemd.services.tcxwave-rapl-unlock = lib.mkIf cfg.raplUnlock.enable {
      description = "Restore Intel RAPL power limits on Toshiba TCxWave 6140-E45";
      wantedBy = [ "multi-user.target" ];
      after = [ "systemd-modules-load.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = "${pkg}/bin/tcxwave-ctl rapl set --pl1-watts ${toString cfg.raplUnlock.pl1Watts} --pl2-watts ${toString cfg.raplUnlock.pl2Watts} --write";
      };
    };

    systemd.services.tcxwave-display-keepalive = lib.mkIf cfg.displayKeepalive.enable {
      description = "Toshiba TCxWave 2x20 Customer Display CGRAM keepalive daemon";
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        Type = "simple";
        Restart = "on-failure";
        RestartSec = 5;
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateTmp = true;
        ExecStart = lib.concatStringsSep " " (
          [
            "${pkg}/bin/tcxwave-ctl"
            "display"
            "keepalive"
            "--interval"
            (toString cfg.displayKeepalive.intervalSeconds)
          ]
          ++ lib.optionals (cfg.displayKeepalive.glyphConfig != null) [
            "--glyph-config"
            (toString cfg.displayKeepalive.glyphConfig)
          ]
          ++ [ "--write" ]
        );
      };
    };
  };
}
