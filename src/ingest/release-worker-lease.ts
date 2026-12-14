import { createServer } from "node:net";
import { createHash } from "node:crypto";

/** An OS-owned local lock: exits/crashes release it without stale PID files. */
export async function acquireReleaseWorkerLease(databaseKey: string, port?: number) {
  const selectedPort = port ?? 30000 + createHash("sha256").update(databaseKey).digest().readUInt32BE(0) % 30000;
  const server = createServer(socket => socket.end());
  const acquired = await new Promise<boolean>((resolve, reject) => {
    server.once("error", (error: NodeJS.ErrnoException) => error.code === "EADDRINUSE" ? resolve(false) : reject(error));
    server.listen({ host: "127.0.0.1", port: selectedPort, exclusive: true }, () => resolve(true));
  });
  if (!acquired) return null;
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("Release worker lock has no local address");
  return {
    port: address.port,
    close: () => new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve())),
  };
}
