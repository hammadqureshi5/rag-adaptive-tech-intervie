import { Upload } from "lucide-react";
import { useRef } from "react";
import { Button } from "@/components/ui/button";

interface FileButtonProps {
  label: string;
  accept: string;
  onFile: (file: File) => void;
  busy?: boolean;
}

/** A button that opens the file picker. */
export function FileButton({ label, accept, onFile, busy }: FileButtonProps) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button variant="outline" size="sm" busy={busy} onClick={() => input.current?.click()}>
        {!busy && <Upload aria-hidden />} {label}
      </Button>
      <input ref={input} type="file" accept={accept} className="sr-only" tabIndex={-1} aria-label={`${label} file`}
             onChange={(e) => {
               const file = e.target.files?.[0];
               e.target.value = "";
               if (file) onFile(file);
             }} />
    </>
  );
}
