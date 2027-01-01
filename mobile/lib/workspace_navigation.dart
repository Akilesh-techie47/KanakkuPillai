import 'dart:math' as math;
import 'package:material_ui/material_ui.dart';

typedef WorkspaceTabLabel = ({String id, String label, IconData icon});

/// Visually readable, horizontally scrollable role navigation when the full
/// label set cannot fit. Stable IDs and selected semantics are independent of
/// translated display text, with a minimum accessible touch target.
class WorkspaceNavigation extends StatelessWidget {
  const WorkspaceNavigation({
    super.key,
    required this.tabs,
    required this.index,
    required this.onSelected,
  });
  final List<WorkspaceTabLabel> tabs;
  final int index;
  final ValueChanged<int> onSelected;

  @override
  Widget build(BuildContext context) {
    final baseStyle = Theme.of(context).textTheme.labelMedium ??
        const TextStyle(fontSize: 12);
    final measuredStyle = baseStyle.copyWith(fontWeight: FontWeight.bold);
    return SafeArea(
      child: Material(
        elevation: 3,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final available = constraints.maxWidth;
            final widths = <double>[];
            for (final tab in tabs) {
              final painter = TextPainter(
                text: TextSpan(text: tab.label, style: measuredStyle),
                textDirection: Directionality.of(context),
                textScaler: MediaQuery.textScalerOf(context),
                maxLines: 1,
              )..layout();
              // Allow translated labels to wrap only if an entire single line is
              // wider than the viewport. Do not clip/ellipsize any label.
              widths.add(math.max(64.0, math.min(available, painter.width.ceilToDouble() + 24)));
              painter.dispose();
            }
            final total = widths.fold<double>(0, (sum, width) => sum + width);
            final extra = total < available ? (available - total) / tabs.length : 0.0;
            return SingleChildScrollView(
              key: const ValueKey('workspace-nav-scroll'),
              scrollDirection: Axis.horizontal,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  for (var i = 0; i < tabs.length; i++)
                    SizedBox(
                      width: widths[i] + extra,
                      child: Semantics(
                        key: ValueKey('nav-semantics-${tabs[i].id}'),
                        label: tabs[i].label,
                        selected: index == i,
                        button: true,
                        excludeSemantics: true,
                        onTap: () => onSelected(i),
                        child: InkWell(
                          key: ValueKey('nav-${tabs[i].id}'),
                          onTap: () => onSelected(i),
                          child: ConstrainedBox(
                            constraints: const BoxConstraints(minHeight: 48),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 10),
                              child: Column(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(
                                    tabs[i].icon,
                                    size: 24,
                                    color: index == i
                                        ? Theme.of(context).colorScheme.primary
                                        : null,
                                  ),
                                  const SizedBox(height: 3),
                                  Text(
                                    tabs[i].label,
                                    textAlign: TextAlign.center,
                                    softWrap: true,
                                    style: baseStyle.copyWith(
                                      fontWeight: index == i ? FontWeight.bold : null,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            );
          },
        ),
      ),
    );
  }
}
