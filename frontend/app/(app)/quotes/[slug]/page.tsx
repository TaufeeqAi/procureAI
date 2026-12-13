import { notFound } from "next/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { QuoteExtraction } from "@/components/quotes/QuoteExtraction";
import { QuoteReviewPanel } from "@/components/quotes/QuoteReviewPanel";
import { getCurrentOrganization } from "@/lib/api/organizations";
import { getQuoteDetail } from "@/lib/api/queries";
import { routes } from "@/lib/constants/routes";

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return { title: slug };
}

export default async function QuoteDetailPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const [quote, organization] = await Promise.all([getQuoteDetail(slug), getCurrentOrganization()]);
  if (!quote) notFound();

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "Quotes", href: routes.quotes() }, { label: slug }]}
        title={`${quote.supplierName} — ${slug}`}
      />
      <div className="grid max-w-5xl gap-6 lg:grid-cols-2">
        <QuoteExtraction quote={quote} />
        <QuoteReviewPanel quote={quote} canReview={organization.permissions.includes("source")} />
      </div>
    </div>
  );
}

