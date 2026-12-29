This README describes the optional credential payload expected under this
`files/` directory for the `trust-center-credential` recipe.

The recipe expects the following files with these exact names:

- `keystore`
  Client credential store used by the signing workflow. This is commonly a
  `.p12` file.
- `truststore`
  Trust store used to validate the remote signing service. This is commonly a
  `.jks` file.
- `trust-center-mpk.crt`
  Public certificate for the primary signing key, in PEM format.
- `trust-center-smpk.crt`
  Public certificate for the secondary signing key, in PEM format.
- `worker.env`
  Environment file used by the signing client helper.

Expected `worker.env` content
-----------------------------

Use one UTF-8 `NAME=VALUE` assignment per line, as shown in
[`worker.env.example`](worker.env.example). The remote signer sources this
file in Bash. The firmware update package generator reads it as data using
the following subset of shell syntax:

- An optional `export ` prefix is accepted. Keep `=` next to the name and value.
- Put comments on separate lines starting with `#`. A trailing ` # comment`
  becomes part of an unquoted value and can cause a quoted value to fail parsing.
- Unquoted values are literal after trimming surrounding whitespace. Backslashes
  are preserved, and additional `=` and `#` characters belong to the value.
- If quoting a value, enclose it fully in single or double quotes. The generator uses
  Python's `shlex.split` for quoted values and expects one token. Prefer single
  quotes for literal `$` or backslashes, since double-quote escaping can differ
  between `shlex` and Bash.
- Use literal values on a single line. The generator does not expand variables,
  run commands or join continued lines.

For compatibility with `runsignclient.sh`, avoid whitespace and shell glob
characters (`*`, `?`, `[`) in values. That helper passes the variables to
the signing client without quoting them.

The currently used variables are:

- `TC_HOST`
  Hostname of the signing service.
- `TC_PORT`
  Port of the signing service.
- `TC_WORKER`
  Signing worker or signer identifier.
- `TC_KEYSTORE_PASSWD`
  Password for `keystore`.
- `TC_TRUSTSTORE_PASSWD`
  Password for `truststore`.

How this directory is used
--------------------------

These files are not meant to be provided by this repository. They are expected
to be prepared by the build environment, for example by:

- a CI pipeline
- a local developer setup
- a downstream product integration

This keeps the recipe reusable while allowing each build environment to provide
its own certificates, credential stores, and connection settings.

Important notes
---------------

- The file names must remain unchanged unless the recipe is updated as well.
- Treat all credential files and passwords as sensitive material.
- Do not commit real credentials or environment secrets to the repository.
