export const api = "/api/lab/career";
export async function readFile<T>(file: File, path: string): Promise<T> {
  if (!file.size || file.size > 1000000) throw Error("Choose a file under 1 MB.");
  const res = await fetch(api + path, {
    method: "POST",
    credentials: "omit",
    headers: { "Content-Type": "application/octet-stream", "X-MerchPilot": "1" },
    body: file,
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.detail || "Could not read that file.");
  return data;
}
export async function downloadCV(kind: "pdf" | "docx", body: object) {
  const res = await fetch(api + "/" + kind, {
    method: "POST",
    credentials: "omit",
    headers: { "Content-Type": "application/json", "X-MerchPilot": "1" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw Error((await res.json()).detail || "Could not export this CV.");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = "CV." + kind;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
