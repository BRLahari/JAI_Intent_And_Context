import type { ReactNode } from "react";
import { useCanAccessGroupPage } from "@/controllers/API/queries/rbac";
import { CustomNavigate } from "@/customization/components/custom-navigate";

type RbacGroupPageGuardProps = {
  children: ReactNode;
};

type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isFetching?: boolean;
};

export function RbacGroupPageGuard({ children }: RbacGroupPageGuardProps) {
  const {
    data: canAccess,
    isLoading,
    isPending,
    isFetching,
  } = useCanAccessGroupPage() as QueryState<boolean>;

  if (isLoading || isPending || (isFetching && canAccess === undefined)) {
    return (
      <div className="flex h-full min-h-40 w-full items-center justify-center text-sm text-muted-foreground">
        Loading groups…
      </div>
    );
  }

  if (!canAccess) {
    return <CustomNavigate to="/" replace />;
  }

  return children;
}
