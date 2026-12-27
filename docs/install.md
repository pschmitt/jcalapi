# Installation

jcalapi needs Python 3.10 or later, unless you use Nix or the container image.
Set at least one calendar up as described in
[Configuration](configuration.md), then start `jcalapi`.

## Nix

```sh
nix run github:pschmitt/jcalapi               # try it
nix profile install github:pschmitt/jcalapi   # install it
```

## Home Manager

The flake exports a Home Manager module that runs jcalapi as a user service.
It takes the package from `inputs`, so the flake input has to be called
`jcalapi` and `inputs` has to be in `extraSpecialArgs`.

```nix
{ inputs, ... }:
{
  imports = [ inputs.jcalapi.homeManagerModules.default ];

  services.jcalapi = {
    enable = true;
    google.credentialsFile = "/run/secrets/google-credentials.json";
    # Passwords, as VARIABLE=value lines
    extraEnvFile = "/run/secrets/jcalapi.env";
  };
}
```

- `google`, `exchange` and `confluence` have options for the variables in
  [Configuration](configuration.md); `extraEnv` sets any other.
- `exchange.password` and `confluence.password` end up in the Nix store, where
  every user can read them. Put `EXCHANGE_PASSWORD` and `CONFLUENCE_PASSWORD`
  into `extraEnvFile` instead.
- The credentials file is copied to `~/.local/state/jcalapi`, which is also
  where a sign-in through the web page is stored.

## pip

```sh
pipx install jcalapi
```

PyPI has the tagged releases. The flake and the container image follow the
`main` branch.

## Container

The image is `ghcr.io/pschmitt/jcalapi`, for amd64 and arm64.

```sh
docker run -it --rm -p 127.0.0.1:7042:7042 \
  -v "$PWD/config:/config" \
  -e GOOGLE_CREDENTIALS=/config/google-credentials.json \
  ghcr.io/pschmitt/jcalapi
```

- Keep `127.0.0.1:` in `-p`. Without it the port is open to your network.
- A Google sign-in is stored next to the credentials file, so the container
  user needs write access to `/config`.
- Pass passwords with `--env-file`, so they do not end up in your shell
  history.
