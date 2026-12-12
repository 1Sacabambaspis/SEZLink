"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowRight, Check, Download, FileCheck2, Plus, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, ApiError, apiUrl, describeSource, useApi } from "@/lib/api";
import type { Locator, ReadinessStatus, SMESummary } from "@/lib/types";
import { SourceReference } from "@/components/atlas/SourceReference";
import { Badge } from "@/components/signal/Badge";
import { Card, CardBody } from "@/components/signal/Card";
import { Field } from "@/components/signal/Field";
import { LoadError, PageHeader, PageSkeleton } from "@/components/signal/Layout";
import { StatusMark } from "@/components/signal/StatusMark";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

const FILE_KIND: Record<string, string> = { pdf: "PDF", docx: "Word", xlsx: "Excel", png: "Image", jpg: "Image", jpeg: "Image" };

function fileKind(name: string): string {
  return FILE_KIND[name.split(".").pop()?.toLowerCase() ?? ""] || "File";
}

/** How a document is described in a list: its kind and how many pages, worksheets or paragraphs it was read as. */
function fileExtent(kind: string, pageCount: number | null): string {
  if (kind === "Word") return "Word document, referenced by paragraph";
  if (!pageCount) return kind;
  if (kind === "Excel") return `${pageCount} ${pageCount === 1 ? "worksheet" : "worksheets"}`;
  return `${pageCount} ${pageCount === 1 ? "page" : "pages"}`;
}

const profileSchema = z.object({
  company_name: z.string().min(2, "Company name is required"),
  registration_number: z.string().optional(),
  sector: z.string().min(2, "Industry sector is required"),
  district: z.string().min(2, "Business location is required"),
  year_established: z.coerce.number({ error: "Enter the year as a number, for example 2012" }).int("Enter a whole year").min(1900, "Enter a year from 1900 onwards").max(2030, "Enter a year up to 2030"),
  employee_count: z.coerce.number({ error: "Enter the number of staff" }).int("Enter a whole number of staff").min(1, "Enter at least 1"),
  capacity_value: z.coerce.number({ error: "Enter the monthly capacity as a number" }).min(0, "Capacity cannot be negative"),
  capacity_unit: z.string().min(2, "Say what the capacity is counted in, for example units/month"),
  product_family: z.string().optional(),
  unit_cost: z.coerce.number({ error: "Enter the unit cost as a number" }).min(0, "Unit cost cannot be negative"),
  business_description: z.string().optional(),
});

type ProfileFormValues = z.infer<typeof profileSchema>;

/** Where a value confirmed from a file came from: the file, the place in it, and who confirmed it. */
interface ProfileSource {
  document_id: number;
  document_name: string;
  page: number | null;
  locator: Locator | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
}

interface FullSMEPayload extends SMESummary {
  profile_sources?: Record<string, ProfileSource>;
  certifications: Array<{
    id: number;
    standard: string;
    name: string;
    issuing_body: string | null;
    certificate_no: string | null;
    expiry_date: string | null;
    status: ReadinessStatus;
    document_id?: number | null;
    document_name: string | null;
    locator?: Locator | null;
    origin_label?: string | null;
  }>;
  capabilities: Array<{
    id: number;
    category: string;
    name: string;
    description: string | null;
    tolerance_mm: number | null;
    status: ReadinessStatus;
    document_id?: number | null;
    document_name: string | null;
    page?: number | null;
    locator?: Locator | null;
    origin_label?: string | null;
  }>;
  machinery: Array<{
    id: number;
    name: string;
    machine_type: string | null;
    control: string | null;
    quantity: number;
    year: number | null;
    specification: string | null;
    status: ReadinessStatus;
  }>;
  evidence_documents: Array<{
    id: number;
    document_name: string;
    page_count: number | null;
    size_bytes: number | null;
    processing_status: string;
    is_demo: boolean;
  }>;
}

const DISTRICTS = [
  { key: "senai", name: "Senai" },
  { key: "johor_bahru", name: "Johor Bahru" },
  { key: "pasir_gudang", name: "Pasir Gudang" },
  { key: "pengerang", name: "Pengerang" },
  { key: "batu_pahat", name: "Batu Pahat" },
  { key: "kluang", name: "Kluang" },
  { key: "segamat", name: "Segamat" },
];

const STEPS = [
  { id: "identity", num: "1", title: "Company details & capacity", required: true },
  { id: "capabilities", num: "2", title: "Capabilities & machinery", required: true },
  { id: "certifications", num: "3", title: "Certifications", required: false },
  { id: "documents", num: "4", title: "Supporting files on record", required: false },
] as const;

/** The mark beside a field whose value was confirmed from a file: where it came from, and what changing it means. */
function sourceNote(source: ProfileSource | undefined) {
  if (!source) return {};
  const place = describeSource(source.locator, source.page).toLowerCase();
  return {
    aside: (
      <span
        className="inline-flex max-w-full items-center gap-1.5 rounded-xs bg-success-tint px-2 py-0.5 text-xs font-medium text-success"
        title={`Confirmed from ${source.document_name}, ${place}${source.confirmed_by ? ` by ${source.confirmed_by}` : ""}${source.confirmed_at ? ` on ${source.confirmed_at}` : ""}`}
      >
        <FileCheck2 className="size-3.5 shrink-0" aria-hidden="true" />
        From a confirmed document
      </span>
    ),
    hint: `Confirmed from ${source.document_name}, ${place}${source.confirmed_by ? ` by ${source.confirmed_by}` : ""}${source.confirmed_at ? ` on ${source.confirmed_at}` : ""}. Saving a different value here replaces it with your own statement.`,
  };
}

const CAPABILITY_CATEGORIES: Array<[string, string]> = [
  ["cnc_machining", "CNC machining"],
  ["sheet_metal_fabrication", "Sheet-metal"],
  ["welding", "Welding"],
  ["coating", "Coating"],
  ["panel_assembly", "Panel assembly"],
  ["cleanroom_packing", "Clean-room packing"],
];

export default function BusinessProfilePage() {
  const { data, loading, error, reload } = useApi<FullSMEPayload>("/smes/me");
  const [step, setStep] = useState<(typeof STEPS)[number]["id"]>("identity");
  const [saving, setSaving] = useState(false);
  const [newCapName, setNewCapName] = useState("");
  const [newCapCat, setNewCapCat] = useState("cnc_machining");
  const [newCapTol, setNewCapTol] = useState("");
  const [newMachineName, setNewMachineName] = useState("");
  const [newMachineQty, setNewMachineQty] = useState("1");
  const [newCertStd, setNewCertStd] = useState("");
  const [newCertName, setNewCertName] = useState("");

  const form = useForm<ProfileFormValues>({
    resolver: zodResolver(profileSchema) as never,
  });
  const errors = form.formState.errors;

  useEffect(() => {
    if (!data) return;
    form.reset({
      company_name: data.company_name,
      registration_number: data.registration_number || "",
      sector: data.sector,
      district: data.district,
      year_established: data.year_established || 2012,
      employee_count: data.employee_count || 1,
      capacity_value: data.capacity_value || 0,
      capacity_unit: data.capacity_unit || "units/month",
      product_family: data.product_family || "",
      unit_cost: data.unit_cost || 0,
      business_description: data.business_description || "",
    });
  }, [data, form]);

  async function onSubmit(values: ProfileFormValues) {
    if (!data) return;
    setSaving(true);
    try {
      await apiFetch(`/smes/${data.id}`, {
        method: "PATCH",
        body: JSON.stringify(values),
      });
      toast.success("Business profile saved and readiness score updated");
      await reload();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save profile");
    } finally {
      setSaving(false);
    }
  }

  async function addCapability(e: React.FormEvent) {
    e.preventDefault();
    if (!data || !newCapName.trim()) return;
    try {
      await apiFetch(`/smes/${data.id}/capabilities`, {
        method: "POST",
        body: JSON.stringify({
          capability_name: newCapName.trim(),
          capability_category: newCapCat,
          tolerance_mm: newCapTol ? Number(newCapTol) : null,
          verification_status: "declared",
        }),
      });
      setNewCapName("");
      setNewCapTol("");
      toast.success("Capability saved as self-declared (attach a document in Documents & review to verify)");
      await reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not add capability");
    }
  }

  async function addMachine(e: React.FormEvent) {
    e.preventDefault();
    if (!data || !newMachineName.trim()) return;
    try {
      await apiFetch(`/smes/${data.id}/machines`, {
        method: "POST",
        body: JSON.stringify({
          name: newMachineName.trim(),
          quantity: Number(newMachineQty) || 1,
          control: "cnc_3_axis",
          verification_status: "declared",
        }),
      });
      setNewMachineName("");
      toast.success("Equipment added to machinery register");
      await reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not add machine");
    }
  }

  async function addCert(e: React.FormEvent) {
    e.preventDefault();
    if (!data || !newCertStd.trim()) return;
    try {
      await apiFetch(`/smes/${data.id}/certifications`, {
        method: "POST",
        body: JSON.stringify({
          standard: newCertStd.trim(),
          certification_name: newCertName.trim() || newCertStd.trim(),
          verification_status: "declared",
        }),
      });
      setNewCertStd("");
      setNewCertName("");
      toast.success("Certification recorded (upload the certificate in Documents & review to verify)");
      await reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not add certification");
    }
  }

  async function removeItem(kind: "capabilities" | "machines" | "certifications", id: number) {
    if (!data) return;
    try {
      await apiFetch(`/smes/${data.id}/${kind}/${id}`, { method: "DELETE" });
      toast.success("Entry removed");
      await reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not remove entry");
    }
  }

  if (loading || !data) {
    return error ? (
      <LoadError error={error} title="Your business profile could not be loaded" onRetry={() => void reload()} className="max-w-xl" />
    ) : (
      <div className="space-y-6" role="status" aria-label="Loading">
        <span className="sr-only">Loading your business profile…</span>
        <PageSkeleton figures={4} />
      </div>
    );
  }

  const sources = data.profile_sources ?? {};
  const completeness = [
    Boolean(data.company_name && data.sector && data.district && data.capacity_value),
    data.capabilities.length > 0 && data.machinery.length > 0,
    data.certifications.length > 0,
    data.evidence_documents.length > 0,
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Business profile"
        description={
          <>
            <span className="font-semibold text-ink-2">{data.company_name}</span>: complete each section at your own pace and save as you go. Every detail here is reused for readiness
            scoring, opportunity matching and partner planning.
          </>
        }
        actions={
          <Button asChild>
            <Link href="/analysis">
              Next: upload &amp; review documents <ArrowRight aria-hidden="true" />
            </Link>
          </Button>
        }
      />

      {/* The four sections of the profile; the open one marked, each complete one ticked */}
      <div className="no-scrollbar -mx-4 flex gap-3 overflow-x-auto px-4 sm:mx-0 sm:px-0 lg:grid lg:grid-cols-4" role="tablist" aria-label="Sections of the business profile">
        {STEPS.map((s, idx) => {
          const active = step === s.id;
          const done = completeness[idx];
          return (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setStep(s.id)}
              className={cn(
                "flex w-56 shrink-0 items-center gap-3 rounded-lg border p-3.5 text-left outline-none transition-[border-color,box-shadow,background-color] duration-150 focus-visible:ring-2 focus-visible:ring-teal-500/50 lg:w-auto",
                active ? "border-teal-500 bg-teal-50 shadow-[inset_0_0_0_1px_var(--color-teal-500)]" : "border-line bg-surface hover:border-line-3 hover:shadow-xs",
              )}
            >
              <span
                className={cn(
                  "tnum flex size-8 shrink-0 items-center justify-center rounded-full font-mono text-[13px] font-semibold",
                  done ? "bg-success text-white" : active ? "bg-teal-600 text-white" : "bg-surface-2 text-ink-2",
                )}
                aria-hidden="true"
              >
                {done ? <Check className="size-4" /> : s.num}
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-semibold leading-snug text-ink">{s.title}</span>
                <span className="block text-xs text-ink-3">{s.required ? "Required" : "Optional"}</span>
              </span>
            </button>
          );
        })}
      </div>

      {/* Section 1: company details and capacity */}
      {step === "identity" && (
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
          <Card className="overflow-hidden">
            <CardBody className="space-y-8 p-5 sm:p-6">
              <div>
                <h2 className="font-display text-lg font-semibold text-ink">Company identity and location</h2>
                <p className="mt-1 text-sm text-ink-3">Fields marked <span className="font-semibold text-teal-700">*</span> are needed for opportunity matching and readiness scoring.</p>
              </div>
              <div className="grid gap-x-6 gap-y-6 sm:grid-cols-2 xl:grid-cols-3">
                <Field label="Company name" htmlFor="company_name" required error={errors.company_name?.message} {...sourceNote(sources.company_name)}>
                  <input id="company_name" {...form.register("company_name")} className={cn("input", errors.company_name && "border-danger")} />
                </Field>
                <Field label="Industry sector" htmlFor="sector" required hint="Used to match buyer opportunities." error={errors.sector?.message}>
                  <input id="sector" {...form.register("sector")} className={cn("input", errors.sector && "border-danger")} />
                </Field>
                <Field label="Business location in Johor" htmlFor="district" required hint="Used for corridor discovery." error={errors.district?.message} {...sourceNote(sources.district)}>
                  <select id="district" {...form.register("district")} className={cn("input", errors.district && "border-danger")}>
                    {DISTRICTS.map((d) => (
                      <option key={d.key} value={d.key}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Registration number (SSM)" htmlFor="registration_number" hint="Optional." error={errors.registration_number?.message} {...sourceNote(sources.registration_number)}>
                  <input id="registration_number" {...form.register("registration_number")} className="input font-mono" />
                </Field>
                <Field label="Year established" htmlFor="year_established" hint="Optional." error={errors.year_established?.message} {...sourceNote(sources.year_established)}>
                  <input id="year_established" type="number" inputMode="numeric" {...form.register("year_established")} className={cn("input font-mono tnum", errors.year_established && "border-danger")} />
                </Field>
                <Field label="Workforce size (employees)" htmlFor="employee_count" hint="Optional." error={errors.employee_count?.message} {...sourceNote(sources.employee_count)}>
                  <input id="employee_count" type="number" inputMode="numeric" {...form.register("employee_count")} className={cn("input font-mono tnum", errors.employee_count && "border-danger")} />
                </Field>
              </div>

              <div className="h-px bg-line" />

              <div>
                <h2 className="font-display text-lg font-semibold text-ink">Production and pricing</h2>
                <p className="mt-1 text-sm text-ink-3">What your business can make in a month, and at what indicative cost.</p>
              </div>
              <div className="grid gap-x-6 gap-y-6 sm:grid-cols-2 xl:grid-cols-3">
                <Field label="Monthly production capacity" htmlFor="capacity_value" required hint="Maximum reliable output per month." error={errors.capacity_value?.message || errors.capacity_unit?.message} {...sourceNote(sources.capacity_value)}>
                  <span className="grid grid-cols-[minmax(0,1fr)_150px] gap-2">
                    <input id="capacity_value" type="number" inputMode="decimal" {...form.register("capacity_value")} className={cn("input font-mono tnum", (errors.capacity_value || errors.capacity_unit) && "border-danger")} />
                    <input aria-label="Capacity unit" {...form.register("capacity_unit")} className={cn("input font-mono", errors.capacity_unit && "border-danger")} />
                  </span>
                </Field>
                <Field label="Indicative unit cost (RM)" htmlFor="unit_cost" hint="Optional. Helps estimate consortium pricing." error={errors.unit_cost?.message}>
                  <input id="unit_cost" type="number" inputMode="decimal" {...form.register("unit_cost")} className={cn("input font-mono tnum", errors.unit_cost && "border-danger")} />
                </Field>
                <Field label="Main product family" htmlFor="product_family" hint="Optional." error={errors.product_family?.message}>
                  <input id="product_family" {...form.register("product_family")} className="input" />
                </Field>
              </div>
              <Field label="Short business description" htmlFor="business_description" hint="Optional. Shown in exported reports." error={errors.business_description?.message}>
                <textarea id="business_description" rows={4} {...form.register("business_description")} className="input resize-y" />
              </Field>

              <div className="flex flex-wrap items-center justify-between gap-4 border-t border-line pt-5">
                <p className="max-w-md text-[13px] leading-relaxed text-ink-3">Saving recalculates your readiness score and opportunity matches.</p>
                <div className="flex flex-wrap items-center gap-2.5">
                  <Button type="button" variant="tertiary" onClick={() => setStep("capabilities")}>
                    Continue to capabilities <ArrowRight aria-hidden="true" />
                  </Button>
                  <Button type="submit" size="lg" disabled={saving}>
                    <Check className="size-4" aria-hidden="true" />
                    {saving ? "Saving…" : "Save progress"}
                  </Button>
                </div>
              </div>
            </CardBody>
          </Card>
        </form>
      )}

      {/* Section 2: capabilities and machinery */}
      {step === "capabilities" && (
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Card className="overflow-hidden">
            <CardBody className="space-y-4 p-5">
              <div>
                <h2 className="font-display text-lg font-semibold text-ink">Manufacturing and technical capabilities</h2>
                <p className="mt-1 text-sm leading-relaxed text-ink-3">Used to check technical compatibility with buyer requirements, including machining tolerances.</p>
              </div>
              <ul className="divide-y divide-line rounded-md border border-line">
                {data.capabilities.length === 0 && <li className="px-3.5 py-4 text-sm text-ink-3">No capability on record yet. Add the first one below.</li>}
                {data.capabilities.map((cap) => (
                  <li key={cap.id} className="flex items-start justify-between gap-3 px-3.5 py-3">
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-ink">
                        {cap.name}
                        {cap.tolerance_mm ? <span className="tnum ml-2 font-mono text-xs font-medium text-teal-700">±{cap.tolerance_mm} mm</span> : null}
                      </p>
                      <p className="text-[13px] text-ink-3">{cap.description || cap.category.replace(/_/g, " ")}</p>
                      {(cap.document_id || cap.origin_label) && (
                        <div className="mt-1.5 flex flex-wrap items-center gap-2">
                          {cap.document_id && (
                            <SourceReference
                              source={{ document_id: cap.document_id, document_name: cap.document_name ?? "Document", page: cap.page ?? null, locator: cap.locator ?? null, document_type: "evidence" }}
                              showDocument
                            />
                          )}
                          {cap.origin_label && <Badge tone={cap.status === "verified" ? "success" : "neutral"}>{cap.origin_label}</Badge>}
                        </div>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <StatusMark status={cap.status} size="xs" />
                      <button
                        type="button"
                        onClick={() => void removeItem("capabilities", cap.id)}
                        aria-label={`Remove ${cap.name}`}
                        className="inline-flex size-8 items-center justify-center rounded-md text-ink-3 transition-colors duration-150 hover:bg-danger-tint hover:text-danger focus-visible:ring-2 focus-visible:ring-teal-500/50"
                      >
                        <Trash2 className="size-4" aria-hidden="true" />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              <form onSubmit={addCapability} className="grid gap-x-4 gap-y-4 rounded-md bg-canvas p-3.5 sm:grid-cols-[minmax(0,1fr)_150px_96px_auto] sm:items-end">
                <Field label="Capability name" htmlFor="new-capability-name">
                  <input id="new-capability-name" value={newCapName} onChange={(e) => setNewCapName(e.target.value)} placeholder="e.g. 5-axis CNC milling" className="input" />
                </Field>
                <Field label="Category" htmlFor="new-capability-category">
                  <select id="new-capability-category" value={newCapCat} onChange={(e) => setNewCapCat(e.target.value)} className="input">
                    {CAPABILITY_CATEGORIES.map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Tolerance ± mm" htmlFor="new-capability-tolerance" hint="Optional.">
                  <input id="new-capability-tolerance" value={newCapTol} onChange={(e) => setNewCapTol(e.target.value)} placeholder="0.02" type="number" step="0.005" inputMode="decimal" className="input font-mono tnum" />
                </Field>
                <Button type="submit" size="lg" disabled={!newCapName.trim()}>
                  <Plus className="size-4" aria-hidden="true" /> Add
                </Button>
              </form>
            </CardBody>
          </Card>

          <Card className="overflow-hidden">
            <CardBody className="space-y-4 p-5">
              <div>
                <h2 className="font-display text-lg font-semibold text-ink">Machinery and inspection equipment</h2>
                <p className="mt-1 text-sm leading-relaxed text-ink-3">Your shop-floor machines and measuring instruments, for industrial readiness checks.</p>
              </div>
              <ul className="divide-y divide-line rounded-md border border-line">
                {data.machinery.length === 0 && <li className="px-3.5 py-4 text-sm text-ink-3">No machine on record yet. Add the first one below.</li>}
                {data.machinery.map((m) => (
                  <li key={m.id} className="flex items-start justify-between gap-3 px-3.5 py-3">
                    <div className="min-w-0">
                      <p className="tnum text-sm font-semibold text-ink">
                        {m.quantity} × {m.name}
                      </p>
                      <p className="text-[13px] text-ink-3">{m.specification || m.control}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <StatusMark status={m.status} size="xs" />
                      <button
                        type="button"
                        onClick={() => void removeItem("machines", m.id)}
                        aria-label={`Remove ${m.name}`}
                        className="inline-flex size-8 items-center justify-center rounded-md text-ink-3 transition-colors duration-150 hover:bg-danger-tint hover:text-danger focus-visible:ring-2 focus-visible:ring-teal-500/50"
                      >
                        <Trash2 className="size-4" aria-hidden="true" />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              <form onSubmit={addMachine} className="grid gap-x-4 gap-y-4 rounded-md bg-canvas p-3.5 sm:grid-cols-[minmax(0,1fr)_84px_auto] sm:items-end">
                <Field label="Machine or instrument" htmlFor="new-machine-name">
                  <input id="new-machine-name" value={newMachineName} onChange={(e) => setNewMachineName(e.target.value)} placeholder="e.g. Coordinate measuring machine" className="input" />
                </Field>
                <Field label="Quantity" htmlFor="new-machine-quantity">
                  <input id="new-machine-quantity" type="number" min={1} inputMode="numeric" value={newMachineQty} onChange={(e) => setNewMachineQty(e.target.value)} className="input font-mono tnum" />
                </Field>
                <Button type="submit" size="lg" disabled={!newMachineName.trim()}>
                  <Plus className="size-4" aria-hidden="true" /> Add
                </Button>
              </form>
            </CardBody>
          </Card>
        </div>
      )}

      {/* Section 3: certifications */}
      {step === "certifications" && (
        <Card className="overflow-hidden">
          <CardBody className="space-y-5 p-5 sm:p-6">
            <div>
              <h2 className="font-display text-lg font-semibold text-ink">Quality, safety and industry certifications</h2>
              <p className="mt-1 text-sm leading-relaxed text-ink-3">A certification added here counts as self-declared until you upload and confirm the certificate in Documents &amp; review.</p>
            </div>
            <ul className="divide-y divide-line rounded-md border border-line">
              {data.certifications.length === 0 && <li className="px-3.5 py-4 text-sm text-ink-3">No certification on record yet.</li>}
              {data.certifications.map((c) => (
                <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-3">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-ink">{c.name}</p>
                    <p className="font-mono text-xs text-ink-3">
                      {c.certificate_no || c.standard}
                      {c.expiry_date ? ` · valid until ${c.expiry_date}` : ""}
                    </p>
                    {(c.document_id || c.origin_label) && (
                      <div className="mt-1.5 flex flex-wrap items-center gap-2">
                        {c.document_id && (
                          <SourceReference
                            source={{ document_id: c.document_id, document_name: c.document_name ?? "Document", page: null, locator: c.locator ?? null, document_type: "evidence" }}
                            showDocument
                          />
                        )}
                        {c.origin_label && <Badge tone={c.status === "verified" ? "success" : "neutral"}>{c.origin_label}</Badge>}
                      </div>
                    )}
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusMark status={c.status} size="xs" />
                    <button
                      type="button"
                      onClick={() => void removeItem("certifications", c.id)}
                      aria-label={`Remove ${c.name}`}
                      className="inline-flex size-8 items-center justify-center rounded-md text-ink-3 transition-colors duration-150 hover:bg-danger-tint hover:text-danger focus-visible:ring-2 focus-visible:ring-teal-500/50"
                    >
                      <Trash2 className="size-4" aria-hidden="true" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
            <form onSubmit={addCert} className="grid gap-x-4 gap-y-4 rounded-md bg-canvas p-3.5 sm:grid-cols-[220px_minmax(0,1fr)_auto] sm:items-end">
              <Field label="Standard" htmlFor="new-cert-standard">
                <input id="new-cert-standard" value={newCertStd} onChange={(e) => setNewCertStd(e.target.value)} placeholder="e.g. ISO 14001" className="input font-mono" />
              </Field>
              <Field label="Full certificate title" htmlFor="new-cert-name" hint="Optional.">
                <input id="new-cert-name" value={newCertName} onChange={(e) => setNewCertName(e.target.value)} placeholder="e.g. Environmental management systems" className="input" />
              </Field>
              <Button type="submit" size="lg" disabled={!newCertStd.trim()}>
                <Plus className="size-4" aria-hidden="true" /> Add certification
              </Button>
            </form>
          </CardBody>
        </Card>
      )}

      {/* Section 4: files on record */}
      {step === "documents" && (
        <Card className="overflow-hidden">
          <CardBody className="space-y-5 p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="font-display text-lg font-semibold text-ink">Supporting documents on file ({data.evidence_documents.length})</h2>
                <p className="mt-1 text-sm leading-relaxed text-ink-3">Private to {data.company_name}. To add one, with what it states read out for you to confirm, open Documents &amp; review.</p>
              </div>
              <Button variant="secondary" asChild>
                <Link href="/analysis">
                  <Plus className="size-4" aria-hidden="true" /> Upload a document
                </Link>
              </Button>
            </div>
            <ul className="divide-y divide-line rounded-md border border-line">
              {data.evidence_documents.length === 0 && <li className="px-3.5 py-4 text-sm text-ink-3">No document on file yet.</li>}
              {data.evidence_documents.map((doc) => (
                <li key={doc.id} className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-ink">{doc.document_name}</p>
                    <p className="font-mono text-xs text-ink-3">
                      {fileExtent(fileKind(doc.document_name), doc.page_count)} · {doc.processing_status === "completed" ? "read" : doc.processing_status === "failed" ? "could not be read" : doc.processing_status}
                      {doc.is_demo ? " · demonstration file" : ""}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    <Button variant="tertiary" size="sm" asChild>
                      <Link href={`/analysis?tab=business&evdoc=${doc.id}`}>Review what it states</Link>
                    </Button>
                    <a
                      href={apiUrl(`/documents/${doc.id}/download`)}
                      className="inline-flex size-9 items-center justify-center rounded-md text-ink-3 transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
                      aria-label={`Download ${doc.document_name}`}
                    >
                      <Download className="size-4" aria-hidden="true" />
                    </a>
                  </div>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  );
}
