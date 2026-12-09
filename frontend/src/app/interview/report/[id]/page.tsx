import ReportClient from "./report-client";

// The report is fetched client-side at request time (not prerenderable).
export const instant = false;

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ReportClient id={id} />;
}
