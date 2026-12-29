package com.example.demo;

import java.util.ArrayList;
import java.util.List;

public class LabelRegistry {

    private static final List<SubConfigType> colorLabels = new ArrayList<>();
    private static final List<SubConfigType> shapeLabels = new ArrayList<>();
    private static final List<SubConfigType> borderLabels = new ArrayList<>();

    static {
        if (ConfigType.ALL_COLORS.contains(ConfigType.Color)) {
            colorLabels.add(SubConfigType.Color_Red);
            colorLabels.add(SubConfigType.Color_Green);
            colorLabels.add(SubConfigType.Color_Blue);
        }
        if (ConfigType.ALL_SHAPES.contains(ConfigType.Shape)) {
            shapeLabels.add(SubConfigType.Shape_Circle);
            shapeLabels.add(SubConfigType.Shape_Square);
        }
        borderLabels.add(SubConfigType.Color_Red);
    }

    public List<SubConfigType> getColorLabels() {
        return normalizeColorLabels(colorLabels.subList(1, colorLabels.size()));
    }

    public List<SubConfigType> getShapeLabels() {
        return shapeLabels;
    }

    public List<SubConfigType> getBorderLabels() {
        return borderLabels;
    }

    public List<SubConfigType> getColorSubTypes() {
        return shapeLabels;
    }

    public List<SubConfigType> normalizeColorLabels(List<SubConfigType> labels) {
        if (labels == null) {
            return new ArrayList<>();
        }
        return labels;
    }
}
