import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.StringJoiner;
import java.util.logging.Level;
import java.util.logging.Logger;

import org.csstudio.display.actions.OpenDisplayAction;
import org.csstudio.display.builder.model.ChildrenProperty;
import org.csstudio.display.builder.model.DisplayModel;
import org.csstudio.display.builder.model.Widget;
import org.csstudio.display.builder.model.WidgetProperty;
import org.csstudio.display.builder.model.persist.ModelLoader;
import org.csstudio.display.builder.model.properties.ActionInfos;
import org.csstudio.display.builder.model.properties.WidgetFont;
import org.csstudio.display.builder.model.spi.ActionInfo;
import org.csstudio.display.builder.model.widgets.EmbeddedDisplayWidget;
import org.csstudio.display.builder.model.widgets.GroupWidget;
import org.csstudio.display.builder.representation.EmbeddedDisplayRepresentationUtil;
import org.csstudio.display.builder.representation.EmbeddedDisplayRepresentationUtil.DisplayAndGroup;
import org.epics.vtype.VNumber;
import org.epics.vtype.VString;
import org.epics.vtype.VType;
import org.phoebus.framework.macros.MacroHandler;
import org.phoebus.framework.macros.MacroOrSystemProvider;
import org.phoebus.framework.macros.Macros;
import org.phoebus.pv.loc.LocalPVFactory;
import org.phoebus.pv.loc.ValueHelper;

/**
 * Loads .bob displays with Phoebus's own display model, the way its display runtime
 * does, and writes what each widget resolves to as JSON.
 *
 * <p>Usage: {@code PhoebusOracle <jobs-file>}. Each line of the jobs file is
 * tab-separated: the output JSON path, the .bob path, then {@code NAME=VALUE} macros
 * handed to the display as an "open display" caller would.
 *
 * <p>Only widgets with an authored tooltip are reported: the tooltip is the key the
 * comparison matches on. A record's {@code chain} names the embedded displays (and
 * displays opened by an action, {@code <tooltip>#open<n>}) it sits in.
 */
public class PhoebusOracle {
    private static final int MAX_DEPTH = 8;

    public static void main(String[] args) throws Exception {
        Logger.getLogger("").setLevel(Level.SEVERE);
        for (String line : Files.readAllLines(Path.of(args[0]), StandardCharsets.UTF_8)) {
            if (line.isBlank())
                continue;
            String[] parts = line.split("\t");
            String json;
            try {
                Macros macros = new Macros();
                for (int i = 2; i < parts.length; i++) {
                    String[] kv = parts[i].split("=", 2);
                    macros.add(kv[0], kv[1]);
                }
                json = run(parts[1], macros);
            } catch (Exception ex) {
                json = "{\"error\": " + q(String.valueOf(ex)) + "}";
            }
            Files.writeString(Path.of(parts[0]), json, StandardCharsets.UTF_8);
        }
    }

    static String run(String path, Macros handed) throws Exception {
        DisplayModel model = ModelLoader.resolveAndLoadModel(null, new File(path).getAbsolutePath());
        // Same order as DisplayRuntimeInstance: preference macros, then the caller's.
        Macros env = new Macros();
        org.csstudio.display.builder.model.Preferences.getMacros().forEachSpec(env::add);
        handed.forEachSpec(env::add);
        model.expandMacros(env);
        StringJoiner out = new StringJoiner(",\n", "[\n", "\n]");
        for (Widget child : model.getChildren())
            dump(child, new ArrayList<>(), true, 0, out);
        return "{\"display\": " + q(model.getName()) + ",\n \"records\": " + out + "}\n";
    }

    static Object value(Widget widget, String name) {
        Optional<WidgetProperty<Object>> property = widget.checkProperty(name);
        return property.isPresent() ? property.get().getValue() : null;
    }

    /** The authored tooltip, resolved; null when the file leaves the default. */
    static String key(Widget widget) {
        Optional<WidgetProperty<Object>> tooltip = widget.checkProperty("tooltip");
        if (tooltip.isEmpty() || tooltip.get().isDefaultValue())
            return null;
        return String.valueOf(tooltip.get().getValue());
    }

    static void dump(Widget widget, List<String> chain, boolean shown, int depth, StringJoiner out) throws Exception {
        Object visible = value(widget, "visible");
        boolean here = shown && !Boolean.FALSE.equals(visible);
        String key = key(widget);
        if (key != null)
            out.add(record(widget, chain, key, visible, here));
        if (depth < MAX_DEPTH && widget instanceof EmbeddedDisplayWidget embed) {
            // The call the embedded display's representation makes.
            DisplayModel inner = EmbeddedDisplayRepresentationUtil.loadDisplayModel(embed,
                    new DisplayAndGroup(embed.propFile().getValue(), embed.propGroupName().getValue()));
            embed.runtimePropEmbeddedModel().setValue(inner);
            List<String> below = extend(chain, key == null ? "?" + widget.getName() : key);
            for (Widget child : inner.getChildren())
                dump(child, below, here, depth + 1, out);
        }
        if (key != null && depth < MAX_DEPTH)
            opened(widget, chain, key, depth, out);
        ChildrenProperty children = ChildrenProperty.getChildren(widget);
        if (children != null)
            for (Widget child : children.getValue())
                dump(child, chain, here, depth, out);
    }

    /** The displays the widget's open_display actions open, as OpenDisplayActionHandler loads them. */
    static void opened(Widget widget, List<String> chain, String key, int depth, StringJoiner out) throws Exception {
        Object actions = value(widget, "actions");
        if (!(actions instanceof ActionInfos infos))
            return;
        int index = 0;
        for (ActionInfo info : infos.getActions()) {
            if (!(info instanceof OpenDisplayAction action))
                continue;
            index++;
            Macros macros = new Macros(action.getMacros());
            macros.expandValues(widget.getEffectiveMacros());
            String file = MacroHandler.replace(new MacroOrSystemProvider(macros), action.getFile());
            file = MacroHandler.replace(widget.getMacrosOrProperties(), file);
            String parent = widget.getDisplayModel().getUserData(DisplayModel.USER_DATA_INPUT_FILE);
            DisplayModel model;
            try {
                model = ModelLoader.resolveAndLoadModel(parent, file);
            } catch (Exception ex) {
                continue;
            }
            model.expandMacros(macros);
            List<String> below = extend(chain, key + "#open" + index);
            for (Widget child : model.getChildren())
                dump(child, below, true, depth + 1, out);
        }
    }

    static List<String> extend(List<String> chain, String key) {
        List<String> below = new ArrayList<>(chain);
        below.add(key);
        return below;
    }

    static String record(Widget widget, List<String> chain, String key, Object visible, boolean shown) {
        StringJoiner names = new StringJoiner(", ", "[", "]");
        for (String name : chain)
            names.add(q(name));
        StringBuilder b = new StringBuilder("  {\"chain\": ").append(names).append(", \"key\": ").append(q(key))
                .append(", \"type\": ").append(q(widget.getType()))
                .append(", \"name\": ").append(q(widget.getName()))
                .append(", \"visible\": ").append(q(visible))
                .append(", \"shown\": ").append(shown);
        // A group draws its children inset by its border and title (GroupRepresentation), which
        // the model does not hold: a position is compared only outside a group.
        boolean inGroup = widget.getParent().orElse(null) instanceof GroupWidget;
        for (String name : inGroup ? List.of("width", "height") : List.of("x", "y", "width", "height"))
            b.append(", ").append(q(name)).append(": ").append(q(value(widget, name)));
        for (String name : List.of("pv_name", "text", "enabled"))
            if (widget.checkProperty(name).isPresent())
                b.append(", ").append(q(name)).append(": ").append(q(value(widget, name)));
        if (value(widget, "font") instanceof WidgetFont font)
            b.append(", \"font_size\": ").append(q(font.getSize()));
        Object pv = value(widget, "pv_name");
        if (pv instanceof String name && name.startsWith("loc://"))
            b.append(", \"local\": ").append(local(name.substring("loc://".length())));
        return b.append("}").toString();
    }

    /** A local PV as Phoebus's LocalPVFactory reads it: name, VType and initial value. */
    static String local(String base) {
        try {
            String[] ntv = ValueHelper.parseName(base);
            List<String> items = ValueHelper.splitInitialItems(ntv[2]);
            Class<? extends VType> type = ntv[1] == null
                    ? LocalPVFactory.determineValueType(items) : LocalPVFactory.parseType(ntv[1]);
            Object init = null;
            if (items != null) {
                VType initial = ValueHelper.getInitialValue(items, type);
                if (initial instanceof VNumber number)
                    init = number.getValue().doubleValue();
                else if (initial instanceof VString string)
                    init = string.getValue();
                else
                    init = String.valueOf(initial);
            }
            return "{\"name\": " + q(ntv[0]) + ", \"type\": " + q(type.getSimpleName())
                    + ", \"typed\": " + (ntv[1] != null) + ", \"init\": " + q(init) + "}";
        } catch (Exception ex) {
            return "{\"error\": " + q(String.valueOf(ex.getMessage())) + "}";
        }
    }

    static String q(Object o) {
        if (o == null)
            return "null";
        if (o instanceof Boolean)
            return o.toString();
        if (o instanceof Number n) {
            double d = n.doubleValue();
            return Double.isFinite(d) ? o.toString() : q(o.toString());
        }
        StringBuilder b = new StringBuilder("\"");
        for (char c : o.toString().toCharArray()) {
            if (c == '"' || c == '\\')
                b.append('\\').append(c);
            else if (c < 0x20)
                b.append(String.format("\\u%04x", (int) c));
            else
                b.append(c);
        }
        return b.append('"').toString();
    }
}
