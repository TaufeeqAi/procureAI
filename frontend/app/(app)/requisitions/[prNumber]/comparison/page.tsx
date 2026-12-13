import { notFound } from "next/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { ComparisonSheetActions } from "@/components/quotes/ComparisonSheetActions";
import { ComparisonSheetTable } from "@/components/quotes/ComparisonSheetTable";
import { EmptyState } from "@/components/shared/states";
import { getComparisonSheet } from "@/lib/api/queries";
import { routes } from "@/lib/constants/routes";

export async function generateMetadata({ params }: { params: Promise<{ prNumber: string }> }) {
  const { prNumber } = await params;
  return { title: `${prNumber} · Comparison sheet` };
}

export default async function ComparisonSheetPage({ params }: { params: Promise<{ prNumber: string }> }) {
  const { prNumber } = await params;
  const sheet = await getComparisonSheet(prNumber);
  if (!sheet) notFound();

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "Requisitions", href: routes.requisitions() },
          { label: prNumber, href: routes.requisition(prNumber) },
          { label: "Quotes", href: routes.requisitionQuotes(prNumber) },
          { label: "Comparison sheet" },
        ]}
        title="Comparison sheet"
        description={`${sheet.materialName} · ${sheet.rows.length} quote${sheet.rows.length === 1 ? "" : "s"}`}
        actions={sheet.rows.length > 0 && <ComparisonSheetActions prNumber={prNumber} />}
      />
      {sheet.rows.length === 0 ? (
        <EmptyState
          title="No quotes yet"
          description="The comparison sheet fills in as suppliers send their quotes."
        />
      ) : (
        <ComparisonSheetTable sheet={sheet} />
      )}
    </div>
  );
}
