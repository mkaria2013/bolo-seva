// React 18's types do not list the `inert` attribute yet. React 18 passes it to the
// DOM as written, so the value is "" (on) or undefined (off). React 19 makes it a boolean.
import "react";

declare module "react" {
  interface HTMLAttributes<T> {
    inert?: "" | undefined;
  }
}
