/**
 * A fresh wrapper around every page in the workspace. Next.js remounts a template on each navigation, which is what
 * lets the same short entrance play each time a page opens: a 220ms fade with a small rise.
 */
export default function Template({ children }: { children: React.ReactNode }) {
  return <div className="m-rise">{children}</div>;
}
