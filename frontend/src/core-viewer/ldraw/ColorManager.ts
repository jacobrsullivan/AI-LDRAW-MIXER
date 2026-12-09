/**
 * ColorManager for LDraw colors (Studio Adapter backed by official 322-color `LDConfig.ldr` registry).
 */

import {
  getColorHexNumber,
  getColorOpacity as getLDConfigOpacity,
  getEdgeHexNumber,
  isColorTranslucent,
} from '../../ldraw-mpd/ldconfigColors';

export class LDrawColorManager {
  public static getLDrawColorValue(colorCode: number): number {
    return getColorHexNumber(colorCode);
  }

  public static isTranslucentColor(colorCode: number): boolean {
    return isColorTranslucent(colorCode);
  }

  public static getColorOpacity(colorCode: number): number {
    return getLDConfigOpacity(colorCode);
  }

  public static getComplementColor(colorCode: number): number {
    return getEdgeHexNumber(colorCode);
  }
}
