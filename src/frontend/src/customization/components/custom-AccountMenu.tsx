import {
  AccountMenu,
  type AccountMenuProps,
} from "@/components/core/appHeaderComponent/components/AccountMenu";

export function CustomAccountMenu(props: AccountMenuProps) {
  return <AccountMenu {...props} />;
}

export default CustomAccountMenu;
