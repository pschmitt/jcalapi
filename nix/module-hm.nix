self:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.jcalapi;
  common = import ./module-common.nix {
    inherit
      self
      config
      lib
      pkgs
      ;
    credentialsSource = cfg.google.credentialsFile;
    clientFile = toString cfg.google.clientFile;
    defaultTarget = "default.target";
  };
in
{
  inherit (common) options;

  config = lib.mkIf cfg.enable {
    # For the jcal command
    home.packages = [ cfg.package ];

    systemd.user.services.jcalapi = {
      Unit = {
        Description = "jcalapi calendar API (user service)";
        # Start after the wanted-by targets so we don't block them from
        # becoming active while jcalapi initialises (Google auth etc. can
        # take minutes on a freshly booted machine).
        After = cfg.wantedBy;
      };
      Install.WantedBy = cfg.wantedBy;

      Service = common.serviceConfig // {
        Environment = lib.mapAttrsToList (n: v: "${n}=${v}") common.environment;
      };
    };
  };
}
