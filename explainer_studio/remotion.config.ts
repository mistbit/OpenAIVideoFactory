import fs from "node:fs";
import { Config } from "@remotion/cli/config";

Config.setVideoImageFormat("png");
Config.setOverwriteOutput(true);

const macChrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
if (fs.existsSync(macChrome)) {
  Config.setBrowserExecutable(macChrome);
}
