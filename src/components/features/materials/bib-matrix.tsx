"use client";

import { useEffect, useState } from "react";
import { save } from "@tauri-apps/plugin-dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Plus, Pencil, Trash2, Download, Search } from "@/components/ui/pixel-icon";
import {
  listBibEntries,
  addBibEntry,
  updateBibEntry,
  deleteBibEntry,
  markBibEntryRead,
  crossrefLookup,
  exportBibMatrix,
} from "@/lib/cli/bibmatrix";
import type { BibEntry, BibEntryFilters, BibEntryInput, BibEntryType, BibReadStatus } from "@/lib/types";

const TYPES: BibEntryType[] = ["article", "preprint", "patent", "other"];
const STATUSES: BibReadStatus[] = ["a_ler", "lendo", "lido", "descartado"];

const DOMAIN_TEXT_FIELDS: Array<{ key: keyof BibEntryInput; label: string }> = [
  { key: "pfas", label: "PFAS" },
  { key: "material", label: "Material" },
  { key: "funcionalizacao", label: "Functionalization" },
  { key: "metodo", label: "Method" },
  { key: "software", label: "Software" },
  { key: "nivel_teoria", label: "Theory level" },
  { key: "solvente", label: "Solvent" },
  { key: "ph", label: "pH" },
  { key: "forca_ionica", label: "Ionic strength" },
  { key: "energia", label: "Energy" },
  { key: "capacidade", label: "Capacity" },
  { key: "cinetica", label: "Kinetics" },
  { key: "relevancia", label: "Relevance" },
];

const DOMAIN_LONG_FIELDS: Array<{ key: keyof BibEntryInput; label: string }> = [
  { key: "mecanismo", label: "Mechanism" },
  { key: "limitacoes", label: "Limitations" },
  { key: "dados_disponiveis", label: "Available data" },
  { key: "citacoes_chave", label: "Key citations" },
  { key: "decisao_uso", label: "Usage decision" },
];

const EMPTY_FORM: BibEntryInput = { type: "article", status_leitura: "a_ler" };

function selectClassName() {
  return "h-8 w-full min-w-0 rounded-none border border-input bg-transparent px-2.5 py-1 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30";
}

export function BibMatrix() {
  const [entries, setEntries] = useState<BibEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [filters, setFilters] = useState<BibEntryFilters>({});

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<BibEntryInput>(EMPTY_FORM);
  const [autoFill, setAutoFill] = useState(true);
  const [formMessage, setFormMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [lookingUp, setLookingUp] = useState(false);

  const refresh = async (nextFilters: BibEntryFilters = filters) => {
    setLoading(true);
    try {
      const data = await listBibEntries(nextFilters);
      setEntries(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh({});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyFilters = () => refresh(filters);

  const openAdd = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormMessage(null);
    setAutoFill(true);
    setDialogOpen(true);
  };

  const openEdit = (entry: BibEntry) => {
    setEditingId(entry.id);
    setForm({ ...entry });
    setFormMessage(null);
    setDialogOpen(true);
  };

  const setField = (key: keyof BibEntryInput, value: string) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const handleLookup = async () => {
    if (!form.doi) {
      setFormMessage("Enter a DOI first.");
      return;
    }
    setLookingUp(true);
    setFormMessage(null);
    try {
      const result = await crossrefLookup(form.doi);
      if ("error" in result) {
        setFormMessage(result.error);
        return;
      }
      setForm((prev) => ({ ...prev, ...result, ...(prev.title ? { title: prev.title } : {}) }));
    } finally {
      setLookingUp(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setFormMessage(null);
    try {
      const result = editingId
        ? await updateBibEntry(editingId, form)
        : await addBibEntry(form, autoFill);
      if ("error" in result) {
        setFormMessage(result.error);
        return;
      }
      setDialogOpen(false);
      await refresh();
    } finally {
      setSaving(false);
    }
  };

  const handleMarkRead = async () => {
    if (!editingId) return;
    const result = await markBibEntryRead(editingId);
    if ("error" in result) {
      setFormMessage(`${result.error}${result.missing ? `: ${result.missing.join(", ")}` : ""}`);
      return;
    }
    setForm((prev) => ({ ...prev, status_leitura: result.status_leitura }));
    await refresh();
  };

  const handleDelete = async (id: string) => {
    await deleteBibEntry(id);
    await refresh();
  };

  const handleExport = async (format: "bib" | "csv") => {
    const target = await save({
      defaultPath: `bibliography.${format}`,
      filters: [{ name: format.toUpperCase(), extensions: [format] }],
    });
    if (!target) return;
    await exportBibMatrix(format, target, filters);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <div className="relative flex-1 min-w-[180px]">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <Input
            value={filters.search ?? ""}
            onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value }))}
            onKeyDown={(e) => e.key === "Enter" && applyFilters()}
            placeholder="Search title/authors..."
            className="pl-9"
          />
        </div>
        <Input
          value={filters.material ?? ""}
          onChange={(e) => setFilters((f) => ({ ...f, material: e.target.value }))}
          onKeyDown={(e) => e.key === "Enter" && applyFilters()}
          placeholder="Material"
          className="w-32"
        />
        <Input
          value={filters.pfas ?? ""}
          onChange={(e) => setFilters((f) => ({ ...f, pfas: e.target.value }))}
          onKeyDown={(e) => e.key === "Enter" && applyFilters()}
          placeholder="PFAS"
          className="w-28"
        />
        <Input
          value={filters.metodo ?? ""}
          onChange={(e) => setFilters((f) => ({ ...f, metodo: e.target.value }))}
          onKeyDown={(e) => e.key === "Enter" && applyFilters()}
          placeholder="Method"
          className="w-32"
        />
        <select
          className={selectClassName() + " w-32"}
          value={filters.status ?? ""}
          onChange={(e) => setFilters((f) => ({ ...f, status: (e.target.value || undefined) as BibReadStatus | undefined }))}
        >
          <option value="">Any status</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <Button variant="outline" size="sm" onClick={applyFilters}>Filter</Button>
        <div className="flex-1" />
        <Button variant="outline" size="sm" onClick={() => handleExport("bib")}>
          <Download className="w-4 h-4" /> .bib
        </Button>
        <Button variant="outline" size="sm" onClick={() => handleExport("csv")}>
          <Download className="w-4 h-4" /> .csv
        </Button>
        <Button size="sm" onClick={openAdd}>
          <Plus className="w-4 h-4" /> Add entry
        </Button>
      </div>

      {loading && <p className="text-sm text-muted-foreground">Loading...</p>}

      {!loading && entries.length === 0 ? (
        <EmptyState icon="file-text" title="No entries yet" hint="Add a source manually or by DOI to start the matrix." />
      ) : (
        <div className="overflow-x-auto border-2 border-border shadow-pixel-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b-2 border-border bg-muted/50 text-left">
                <th className="p-2 font-bold">Citekey</th>
                <th className="p-2 font-bold">Year</th>
                <th className="p-2 font-bold">Type</th>
                <th className="p-2 font-bold">Title</th>
                <th className="p-2 font-bold">Material</th>
                <th className="p-2 font-bold">PFAS</th>
                <th className="p-2 font-bold">Status</th>
                <th className="p-2 font-bold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id} className="border-b border-border last:border-0 hover:bg-muted/30">
                  <td className="p-2 whitespace-nowrap">{entry.citekey}</td>
                  <td className="p-2">{entry.year ?? "-"}</td>
                  <td className="p-2">
                    {entry.type && <Badge variant="outline" className="text-xs">{entry.type}</Badge>}
                  </td>
                  <td className="p-2 max-w-xs truncate" title={entry.title ?? ""}>{entry.title ?? "-"}</td>
                  <td className="p-2">{entry.material ?? "-"}</td>
                  <td className="p-2">{entry.pfas ?? "-"}</td>
                  <td className="p-2">
                    <Badge variant={entry.status_leitura === "lido" ? "default" : "outline"} className="text-xs">
                      {entry.status_leitura}
                    </Badge>
                  </td>
                  <td className="p-2">
                    <div className="flex gap-1">
                      <Button variant="ghost" size="icon-sm" onClick={() => openEdit(entry)}>
                        <Pencil className="w-4 h-4" />
                      </Button>
                      <Button variant="ghost" size="icon-sm" onClick={() => handleDelete(entry.id)}>
                        <Trash2 className="w-4 h-4" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{editingId ? "Edit entry" : "Add entry"}</DialogTitle>
          </DialogHeader>

          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div className="col-span-2 flex gap-2 items-end">
                <div className="flex-1">
                  <Label>DOI</Label>
                  <Input value={form.doi ?? ""} onChange={(e) => setField("doi", e.target.value)} placeholder="10.1021/..." />
                </div>
                <Button variant="outline" size="sm" onClick={handleLookup} disabled={lookingUp}>
                  {lookingUp ? "Looking up..." : "Lookup (Crossref)"}
                </Button>
              </div>

              <div className="col-span-2">
                <Label>Title</Label>
                <Textarea value={form.title ?? ""} onChange={(e) => setField("title", e.target.value)} />
              </div>

              <div>
                <Label>Authors</Label>
                <Input value={form.authors ?? ""} onChange={(e) => setField("authors", e.target.value)} placeholder="Family, G.; Family2, G2." />
              </div>
              <div>
                <Label>Venue</Label>
                <Input value={form.venue ?? ""} onChange={(e) => setField("venue", e.target.value)} />
              </div>

              <div>
                <Label>Year</Label>
                <Input value={form.year ?? ""} onChange={(e) => setField("year", e.target.value)} />
              </div>
              <div>
                <Label>Type</Label>
                <select
                  className={selectClassName()}
                  value={form.type ?? "article"}
                  onChange={(e) => setField("type", e.target.value)}
                >
                  {TYPES.map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </select>
              </div>

              {DOMAIN_TEXT_FIELDS.map(({ key, label }) => (
                <div key={key}>
                  <Label>{label}</Label>
                  <Input
                    value={(form[key] as string) ?? ""}
                    onChange={(e) => setField(key, e.target.value)}
                  />
                </div>
              ))}
            </div>

            {DOMAIN_LONG_FIELDS.map(({ key, label }) => (
              <div key={key}>
                <Label>{label}</Label>
                <Textarea
                  value={(form[key] as string) ?? ""}
                  onChange={(e) => setField(key, e.target.value)}
                />
              </div>
            ))}

            {!editingId && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={autoFill} onChange={(e) => setAutoFill(e.target.checked)} />
                Auto-fill blank fields from Crossref when saving (if DOI is set)
              </label>
            )}

            {editingId && (
              <div className="flex items-center gap-2">
                <Badge variant="outline" className="text-xs">status: {form.status_leitura}</Badge>
                {form.status_leitura !== "lido" && (
                  <Button variant="outline" size="sm" onClick={handleMarkRead}>Mark as read</Button>
                )}
              </div>
            )}

            {formMessage && <p className="text-sm text-destructive">{formMessage}</p>}
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button onClick={handleSave} disabled={saving}>{saving ? "Saving..." : "Save"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
