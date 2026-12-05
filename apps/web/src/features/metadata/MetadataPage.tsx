import { useEffect, useRef, useState, type FormEvent } from "react";

import { localToday, searchMetadata } from "../../lib/api/metadata";
import { toDag } from "./adapters";
import ResultsPanel from "./ResultsPanel";
import SearchPanel from "./SearchPanel";
import type { Dag, SearchFilters } from "./types";

const initialFilters: SearchFilters = {
  dagName: "",
  unitName: "",
  taskName: "",
  applicationId: "",
  status: "All",
  startDate: "",
  endDate: "",
};

export default function MetadataPage() {
  const [filters, setFilters] = useState<SearchFilters>(initialFilters);
  const [filteredData, setFilteredData] = useState<Dag[]>([]);
  const [hasSearched, setHasSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDag, setSelectedDag] = useState<Dag | null>(null);
  const activeRequest = useRef<AbortController | null>(null);

  useEffect(() => () => activeRequest.current?.abort(), []);

  const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setLoading(true);
    setError(null);
    setHasSearched(false);
    setSelectedDag(null);
    setFilteredData([]);
    try {
      const results = await searchMetadata(
        {
          name: filters.dagName.trim(),
          businessUnit: filters.unitName.trim(),
          applicationId: filters.applicationId.trim(),
          date: filters.startDate || localToday(),
        },
        controller.signal,
      );
      if (!controller.signal.aborted) {
        setFilteredData(results.map(toDag));
        setHasSearched(true);
      }
    } catch (reason) {
      if (!controller.signal.aborted) {
        setError(reason instanceof Error ? reason.message : "Metadata search failed.");
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  };

  const handleReset = () => {
    activeRequest.current?.abort();
    setFilters(initialFilters);
    setFilteredData([]);
    setHasSearched(false);
    setSelectedDag(null);
    setError(null);
    setLoading(false);
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      <main className="w-full p-2 md:p-2">
        <SearchPanel filters={filters} setFilters={setFilters} onSearch={handleSearch} onReset={handleReset} />
        {loading && <p className="mt-4 text-sm text-slate-600" role="status">Searching metadata…</p>}
        {error && <p className="mt-4 text-sm text-red-700" role="alert">{error}</p>}
        {hasSearched && (
          <ResultsPanel
            filteredData={filteredData}
            selectedDag={selectedDag}
            onSelectDag={setSelectedDag}
            onCloseDrawer={() => setSelectedDag(null)}
          />
        )}
      </main>
    </div>
  );
}
