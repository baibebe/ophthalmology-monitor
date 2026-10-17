import { redirect } from "next/navigation";
import NavBar from "@/components/NavBar";
import { getSession } from "@/lib/server-session";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const session = await getSession();
  if (!session) redirect("/login");
  return (
    <>
      <NavBar session={session} />
      <main className="wrap">{children}</main>
    </>
  );
}
