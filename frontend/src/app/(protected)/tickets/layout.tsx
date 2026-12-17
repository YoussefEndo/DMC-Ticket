import { requirePageUser } from "@/lib/auth";

export default async function TicketsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  await requirePageUser("DEMANDEUR");
  return <>{children}</>;
}
