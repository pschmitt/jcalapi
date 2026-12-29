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
    # The service has its own user, systemd hands it the files
    credentialsSource = "%d/google-credentials";
    clientFile = "%d/google-client";
    defaultTarget = "multi-user.target";
  };
in
{
  inherit (common) options;

  config = lib.mkIf cfg.enable {
    # For the jcal command
    environment.systemPackages = [ cfg.package ];

    systemd.services.jcalapi = {
      description = "jcalapi calendar API";
      inherit (cfg) wantedBy;
      wants = [ "network-online.target" ];
      # After the wanted-by targets, to not delay the boot
      after = [ "network-online.target" ] ++ cfg.wantedBy;

      environment = {
        XDG_CACHE_HOME = "%C";
      }
      // common.environment;

      serviceConfig = common.serviceConfig // {
        DynamicUser = true;
        CacheDirectory = "jcalapi";
        CacheDirectoryMode = "0700";
        LoadCredential =
          lib.optional (
            cfg.google.credentialsFile != null
          ) "google-credentials:${toString cfg.google.credentialsFile}"
          ++ lib.optional (cfg.google.clientFile != null) "google-client:${toString cfg.google.clientFile}";

        CapabilityBoundingSet = "";
        LockPersonality = true;
        PrivateDevices = true;
        ProtectClock = true;
        ProtectControlGroups = true;
        ProtectHome = true;
        ProtectKernelLogs = true;
        ProtectKernelModules = true;
        ProtectKernelTunables = true;
        RestrictAddressFamilies = [
          "AF_INET"
          "AF_INET6"
          "AF_UNIX"
        ];
        RestrictNamespaces = true;
        SystemCallArchitectures = "native";
      };
    };
  };
}
