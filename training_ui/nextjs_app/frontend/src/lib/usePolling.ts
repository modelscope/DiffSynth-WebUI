import { useCallback, useEffect, useRef, useState } from "react";

// Schedule from completion, so slow requests cannot accumulate or overwrite newer results.
export function usePolling<T>(load: () => Promise<T>, interval: number | ((data?: T) => number)) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const request = useRef(0);

  const reload = useCallback(async () => {
    const version = ++request.current;
    setLoading(true);
    try {
      const result = await load();
      if (request.current === version) {
        setData(result);
        setError("");
      }
    } catch (failure) {
      if (request.current === version) setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      if (request.current === version) setLoading(false);
    }
  }, [load]);

  useEffect(() => {
    void reload();
    return () => { request.current++; };
  }, [reload]);

  const delay = typeof interval === "number" ? interval : interval(data);
  useEffect(() => {
    if (loading || delay <= 0) return;
    const timer = setTimeout(reload, delay);
    return () => clearTimeout(timer);
  }, [loading, delay, reload]);

  return { data, error, reload };
}
