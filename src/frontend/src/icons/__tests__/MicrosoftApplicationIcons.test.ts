import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { lazyIconsMapping } from "../lazyIconImports";
import { MicrosoftIcon } from "../Microsoft";
import { MicrosoftBookingsIcon } from "../MicrosoftBookings";
import { MicrosoftCalendarIcon } from "../MicrosoftCalendar";
import { MicrosoftDataverseIcon } from "../MicrosoftDataverse";
import { MicrosoftDynamicsIcon } from "../MicrosoftDynamics";
import { MicrosoftExcelIcon } from "../MicrosoftExcel";
import { MicrosoftFabricIcon } from "../MicrosoftFabric";
import { MicrosoftOneDriveIcon } from "../MicrosoftOneDrive";
import { MicrosoftOneNoteIcon } from "../MicrosoftOneNote";
import { MicrosoftOutlookIcon } from "../MicrosoftOutlook";
import { MicrosoftPlannerIcon } from "../MicrosoftPlanner";
import { MicrosoftPowerBIIcon } from "../MicrosoftPowerBI";
import { MicrosoftPowerPointIcon } from "../MicrosoftPowerPoint";
import { MicrosoftSharePointIcon } from "../MicrosoftSharePoint";
import { MicrosoftTeamsIcon } from "../MicrosoftTeams";
import { MicrosoftToDoIcon } from "../MicrosoftToDo";

const applicationIconNames = [
  "MicrosoftOutlook",
  "MicrosoftCalendar",
  "MicrosoftSharePoint",
  "MicrosoftTeams",
  "MicrosoftExcel",
  "MicrosoftToDo",
  "MicrosoftOneDrive",
  "MicrosoftPlanner",
  "MicrosoftOneNote",
  "MicrosoftBookings",
  "MicrosoftPowerBI",
  "MicrosoftFabric",
  "MicrosoftDataverse",
  "MicrosoftDynamics",
  "MicrosoftPowerPoint",
] as const;

const applicationIcons = {
  MicrosoftOutlook: MicrosoftOutlookIcon,
  MicrosoftCalendar: MicrosoftCalendarIcon,
  MicrosoftSharePoint: MicrosoftSharePointIcon,
  MicrosoftTeams: MicrosoftTeamsIcon,
  MicrosoftExcel: MicrosoftExcelIcon,
  MicrosoftToDo: MicrosoftToDoIcon,
  MicrosoftOneDrive: MicrosoftOneDriveIcon,
  MicrosoftPlanner: MicrosoftPlannerIcon,
  MicrosoftOneNote: MicrosoftOneNoteIcon,
  MicrosoftBookings: MicrosoftBookingsIcon,
  MicrosoftPowerBI: MicrosoftPowerBIIcon,
  MicrosoftFabric: MicrosoftFabricIcon,
  MicrosoftDataverse: MicrosoftDataverseIcon,
  MicrosoftDynamics: MicrosoftDynamicsIcon,
  MicrosoftPowerPoint: MicrosoftPowerPointIcon,
} satisfies Record<(typeof applicationIconNames)[number], unknown>;

describe("Microsoft application icon mapping", () => {
  it.each(Object.entries(applicationIcons))("exports %sIcon", (_name, Icon) => {
    expect(Icon).toBeDefined();
  });

  it.each(Object.entries(applicationIcons))(
    "loads %s through lazy icon map",
    async (name, Icon) => {
      const importedIcon =
        await lazyIconsMapping[name as keyof typeof lazyIconsMapping]();

      expect(importedIcon.default).toBe(Icon);
    },
  );

  it.each(applicationIconNames)("registers %s in eager icon map", (name) => {
    const eagerIconImports = readFileSync(
      join(__dirname, "..", "eagerIconImports.ts"),
      "utf8",
    );

    expect(eagerIconImports).toContain(`import { ${name}Icon }`);
    expect(eagerIconImports).toContain(`${name}: ${name}Icon`);
  });

  it("does not add downloaded SVG or raw product asset files", () => {
    const forbiddenAssetPattern =
      /(official|logo|product|svg|icon[-_]?asset|download)/i;

    for (const iconName of applicationIconNames) {
      const fileNames = readdirSync(join(__dirname, "..", iconName));

      expect(fileNames).toEqual(["index.tsx"]);
      expect(
        fileNames.some((fileName) => forbiddenAssetPattern.test(fileName)),
      ).toBe(false);
    }
  });

  it("keeps the Microsoft bundle icon registered separately", async () => {
    const importedIcon = await lazyIconsMapping.Microsoft();

    expect(importedIcon.default).toBe(MicrosoftIcon);
    expect(
      readFileSync(join(__dirname, "..", "eagerIconImports.ts"), "utf8"),
    ).toContain("Microsoft: MicrosoftIcon");
  });
});
