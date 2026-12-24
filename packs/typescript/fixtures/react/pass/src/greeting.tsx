import { forwardRef, memo } from "react";
import { useSession } from "./session.tsx";

type GreetingProps = { size?: number };

export const Greeting = memo(
  forwardRef<HTMLParagraphElement, GreetingProps>(({ size = 1 }, ref) => {
    const { user } = useSession();
    return (
      <p ref={ref} title="it's here">
        Don't say {"{} as Session"} to {user} // {size}
      </p>
    );
  }),
);

export const Rule = () => <hr />;
