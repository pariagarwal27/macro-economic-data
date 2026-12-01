const SECRET_ENV_NAME = /(?:API_KEY|SECRET|TOKEN|PASSWORD|PRIVATE_KEY)$/i;

/** Remove configured credentials and common credential-bearing URL fragments from diagnostics. */
export function sanitizeErrorMessage(error: unknown): string {
  let message = error instanceof Error ? error.message : String(error);

  for (const [name, value] of Object.entries(process.env)) {
    if (!value || value.length < 4 || (!SECRET_ENV_NAME.test(name) && name !== "LSEG_WORKER_URL")) continue;
    message = message.replaceAll(value, "[redacted]");
  }

  return message
    .replace(/\b(Bearer\s+)[^\s,;]+/gi, "$1[redacted]")
    .replace(/([?&](?:api[_-]?key|registrationkey|key|token|access_token|client_secret|password)=)[^&#\s)]+/gi, "$1[redacted]")
    .replace(/((?:api[_-]?key|registrationkey|access_token|client_secret|token|password)\s*[=:]\s*)[^\s,;&]+/gi, "$1[redacted]")
    .replace(/("(?:api[_-]?key|registrationkey|key|token|access_token|client_secret|password)"\s*:\s*")[^"]+("?)/gi, "$1[redacted]$2");
}
