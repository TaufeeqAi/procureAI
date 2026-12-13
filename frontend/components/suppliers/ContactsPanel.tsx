"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Mail, MessageCircle, Star, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { FormError } from "@/components/ui/Form";
import { Input } from "@/components/ui/Input";
import { BrowserApiError } from "@/lib/api/browser";
import { addContact, removeContact, updateContact } from "@/lib/api/sourcing-actions";
import { formatPhone } from "@/lib/constants/india";
import type { SupplierContact } from "@/types/supplier";

function messageOf(error: unknown): string {
  return error instanceof BrowserApiError ? error.message : "Something went wrong. Try again.";
}

/** Who at a supplier receives RFQs. The primary contact is preselected when sending. */
export function ContactsPanel({
  supplierCode,
  contacts,
  canEdit,
}: {
  supplierCode: string;
  contacts: SupplierContact[];
  canEdit: boolean;
}) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", phone: "" });
  const [saving, setSaving] = useState(false);

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      router.refresh();
    } catch (problem) {
      setError(messageOf(problem));
    }
  }

  async function onAdd(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await addContact(supplierCode, {
        name: form.name.trim(),
        email: form.email.trim() || null,
        phone: form.phone.trim() || null,
      });
      setForm({ name: "", email: "", phone: "" });
      setAdding(false);
      router.refresh();
    } catch (problem) {
      setError(messageOf(problem));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-3">
      {contacts.length === 0 && (
        <p className="text-sm text-ink-secondary">
          No contacts yet. Add someone with an email address or WhatsApp number to send them RFQs.
        </p>
      )}
      <ul className="divide-y divide-border">
        {contacts.map((contact) => (
          <li key={contact.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
            <div className="min-w-0">
              <p className="flex items-center gap-2 text-sm font-medium text-ink-primary">
                {contact.name}
                {contact.isPrimary && <Badge tone="info">Primary</Badge>}
              </p>
              <p className="mt-0.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-secondary">
                {contact.email && (
                  <span className="inline-flex items-center gap-1">
                    <Mail className="h-3 w-3" aria-hidden="true" /> {contact.email}
                  </span>
                )}
                {contact.phone && (
                  <span className="inline-flex items-center gap-1">
                    <MessageCircle className="h-3 w-3" aria-hidden="true" /> {formatPhone(contact.phone)}
                  </span>
                )}
                <span className="text-ink-tertiary">
                  {contact.obtainedVia === "IMPORTED" ? "Imported" : "Added"}{" "}
                  {new Date(contact.obtainedAt).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                </span>
              </p>
            </div>
            {canEdit && (
              <div className="flex gap-1">
                {!contact.isPrimary && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => run(() => updateContact(supplierCode, contact.id, { isPrimary: true }))}
                  >
                    <Star className="h-3.5 w-3.5" aria-hidden="true" /> Make primary
                  </Button>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`Remove ${contact.name}`}
                  onClick={() => {
                    if (window.confirm(`Remove ${contact.name}? RFQs already sent keep their history.`)) {
                      void run(() => removeContact(supplierCode, contact.id));
                    }
                  }}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <FormError message={error} />
      {canEdit &&
        (adding ? (
          <form onSubmit={onAdd} className="space-y-3 rounded-md border border-border bg-canvas p-3">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <Input
                aria-label="Name"
                placeholder="Name"
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
              <Input
                aria-label="Email"
                type="email"
                placeholder="Email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
              />
              <Input
                aria-label="WhatsApp number"
                inputMode="tel"
                placeholder="WhatsApp, e.g. +91 98765 43210"
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
              />
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm" loading={saving}>
                Add contact
              </Button>
              <Button type="button" variant="secondary" size="sm" onClick={() => setAdding(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>
            Add contact
          </Button>
        ))}
    </div>
  );
}
