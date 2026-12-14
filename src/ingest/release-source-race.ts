/** Race equivalent official sources, accepting only the required publication.
 * A fast stale response must never cancel a slower current response. */
export async function raceFreshRelease<T>(
  sources: Array<(signal: AbortSignal) => Promise<T | null>>,
  accept: (value: T) => boolean,
): Promise<T | null> {
  const controllers = sources.map(() => new AbortController());
  try {
    return await Promise.any(sources.map(async (load, index) => {
      const result = await load(controllers[index].signal);
      if (result === null || !accept(result)) throw new Error("Publication not yet available");
      return result;
    }));
  } catch {
    return null;
  } finally {
    controllers.forEach(controller => controller.abort());
  }
}
