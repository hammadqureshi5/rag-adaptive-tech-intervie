import { useEffect, useState } from "react";

/** Seconds until `deadline` (a performance.now() value), updated about four times a second. */
export function useCountdown(deadline: number): number {
  const read = () => Math.max(0, (deadline - performance.now()) / 1000);
  const [seconds, setSeconds] = useState(read);
  useEffect(() => {
    setSeconds(read());
    const timer = setInterval(() => setSeconds(read()), 250);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deadline]);
  return seconds;
}
