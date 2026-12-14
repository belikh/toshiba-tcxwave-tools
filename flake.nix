{
  description = "Linux userspace tools, udev rules, systemd units, and NixOS module for Toshiba TCxWave 6140-E45 POS systems";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      tcxwave-tools = pkgs.python3Packages.buildPythonApplication {
        pname = "toshiba-tcxwave-tools";
        version = "0.1.0";
        pyproject = true;
        src = self;

        build-system = [ pkgs.python3Packages.setuptools ];

        nativeCheckInputs = [ pkgs.python3Packages.pytestCheckHook ];

        postInstall = ''
          install -Dm644 udev/99-toshiba-tcxwave.rules $out/lib/udev/rules.d/99-toshiba-tcxwave.rules
        '';

        meta = with pkgs.lib; {
          description = "Linux hardware control tools for Toshiba TCxWave 6140-E45 POS systems";
          homepage = "https://github.com/belikh/toshiba-tcxwave-tools";
          license = licenses.mit;
          platforms = [ "x86_64-linux" ];
          mainProgram = "tcxwave-ctl";
        };
      };
    in
    {
      packages.${system} = {
        default = tcxwave-tools;
        toshiba-tcxwave-tools = tcxwave-tools;
      };

      apps.${system}.default = {
        type = "app";
        program = "${tcxwave-tools}/bin/tcxwave-ctl";
      };

      devShells.${system}.default = pkgs.mkShell {
        packages = [
          pkgs.python3
          pkgs.python3Packages.pytest
        ];
      };

      nixosModules.default = import ./nix/module.nix { inherit self; };
    };
}
