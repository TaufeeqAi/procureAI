"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { FormError } from "@/components/auth/AuthCard";
import { BrowserApiError } from "@/lib/api/browser";
import { acceptInvitation, selectOrganization } from "@/lib/api/organization-actions";
import { reloadTo } from "@/lib/utils/reload-to";

export function AcceptInvitation({ token, organizationName }: { token: string; organizationName: string }) {
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function accept() {
    setLoading(true);
    setError(null);
    try {
      const company = await acceptInvitation(token);
      await selectOrganization(company.id);
      reloadTo("/dashboard");
    } catch (problem) {
      setError(problem instanceof BrowserApiError ? problem.message : "Couldn't accept the invitation. Try again.");
      setLoading(false);
    }
  }

  return (
    <div className="space-y-3">
      <FormError message={error} />
      <Button type="button" onClick={accept} loading={loading} className="w-full justify-center">
        Join {organizationName}
      </Button>
    </div>
  );
}
