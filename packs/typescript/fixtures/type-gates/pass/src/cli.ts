// The types of the till lag behind its program.
// @ts-expect-error
import { till } from "till";

// @ts-expect-error the drawer is not in the types either
till.drawer.open();
