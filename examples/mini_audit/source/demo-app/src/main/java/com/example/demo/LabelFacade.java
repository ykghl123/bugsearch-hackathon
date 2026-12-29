package com.example.demo;

import java.util.ArrayList;
import java.util.List;

public class LabelFacade {

    private final LabelRegistry registry = new LabelRegistry();

    public List<SubConfigType> getAllLabels() {
        List<SubConfigType> result = new ArrayList<>();
        result.addAll(registry.getColorLabels());
        result.addAll(registry.getShapeLabels());
        result.addAll(registry.getBorderLabels());
        return result;
    }
}
