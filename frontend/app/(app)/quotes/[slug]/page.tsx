import { notFound } from "next/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { AttachmentsPanel } from "@/components/attachments/AttachmentsPanel";
import { QuoteExtraction } from "@/components/quotes/QuoteExtraction";
import { QuoteReviewPanel } from "@/components/quotes/QuoteReviewPanel";
import { getCurrentOrganization } from "@/lib/api/organizations";
import { getQuoteDetail, listQuoteFiles } from "@/lib/api/queries";
import { routes } from "@/lib/constants/routes";

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return { title: slug };
}

export default async function QuoteDetailPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const [quote, organization] = await Promise.all([getQuoteDetail(slug), getCurrentOrganization()]);
  if (!quote) notFound();
  const files = await listQuoteFiles(slug);

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "Quotes", href: routes.quotes() }, { label: slug }]}
        title={`${quote.supplierName} — ${slug}`}
      />
      <div className="grid max-w-5xl gap-6 lg:grid-cols-2">
        <QuoteExtraction quote={quote} />
        <div className="space-y-6">
          <QuoteReviewPanel quote={quote} canReview={organization.permissions.includes("source")} />
          {quote.submittedVia === "SUPPLIER_LINK" && (
            <div className="rounded-lg border border-border bg-surface p-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Supplier&apos;s files</h2>
              <AttachmentsPanel list={files} canEdit={false} emptyText="The supplier didn't attach any files." />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

