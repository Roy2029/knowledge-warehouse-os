const STATUS_COLORS: Record<string, string> = {
  new: "bg-gray-100 text-gray-600",
  fetching: "bg-blue-100 text-blue-700",
  fetched: "bg-blue-100 text-blue-700",
  parsing: "bg-yellow-100 text-yellow-700",
  parsed: "bg-green-100 text-green-700",
  extracting_audio: "bg-orange-100 text-orange-700",
  extracted_audio: "bg-orange-100 text-orange-700",
  transcribing: "bg-cyan-100 text-cyan-700",
  transcribed: "bg-cyan-100 text-cyan-700",
  chunking: "bg-purple-100 text-purple-700",
  chunked: "bg-purple-100 text-purple-700",
  embedding: "bg-indigo-100 text-indigo-700",
  indexed: "bg-emerald-100 text-emerald-700",
  clustered: "bg-teal-100 text-teal-700",
  ready: "bg-green-100 text-green-700",
  failed: "bg-red-100 text-red-600",
};

interface StatusBadgeProps {
  status: string;
}

export default function StatusBadge({ status }: StatusBadgeProps) {
  const cls = STATUS_COLORS[status] || "bg-gray-100 text-gray-600";
  return (
    <span className={`inline-block px-2 py-0.5 text-xs rounded font-medium ${cls}`}>
      {status}
    </span>
  );
}
