"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Field, FormError } from "@/components/auth/AuthCard";
import { BrowserApiError } from "@/lib/api/browser";
import { createOrganization, selectOrganization } from "@/lib/api/organization-actions";
import { reloadTo } from "@/lib/utils/reload-to";

const GSTIN = /^[0-9]{2}[A-Z0-9]{13}$/;

export function CreateCompanyForm() {
  const [name, setName] = useState("");
  const [gstin, setGstin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanGstin = gstin.trim().toUpperCase();
    if (cleanGstin && !GSTIN.test(cleanGstin)) {
      setError("A GSTIN is 15 characters: 2 digits, then 13 letters or digits.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const company = await createOrganization({ name: name.trim(), ...(cleanGstin ? { gstin: cleanGstin } : {}) });
      await selectOrganization(company.id);
      reloadTo("/dashboard");
    } catch (problem) {
      setError(problem instanceof BrowserApiError ? problem.message : "Couldn't create the company. Try again.");
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4" noValidate>
      <Field id="company" label="Company name">
        <Input
          id="company"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="Acme Gears Pvt Ltd"
          autoComplete="organization"
          required
        />
      </Field>
      <Field id="gstin" label="GSTIN (optional)" hint="Used for GST on purchase orders. You can add it later.">
        <Input
          id="gstin"
          value={gstin}
          onChange={(event) => setGstin(event.target.value.toUpperCase())}
          maxLength={15}
          placeholder="27AAPFU0939F1ZV"
        />
      </Field>
      <FormError message={error} />
      <Button type="submit" className="w-full justify-center" loading={loading} disabled={name.trim().length < 2}>
        Create company
      </Button>
    </form>
  );
}
