import 'package:material_ui/material_ui.dart';

import 'theme.dart';

Decoration? pencilOutline(BuildContext context) =>
    Theme.of(context).cardTheme.shape is PencilBorder
        ? const ShapeDecoration(shape: PencilBorder())
        : null;

/// A compact introduction for the owner’s read-only workspace.
class OwnerWelcomeCard extends StatelessWidget {
  const OwnerWelcomeCard({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = yuvaColorsOf(context);
    final text = Theme.of(context).textTheme;
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [colors.heroStart, colors.heroEnd],
        ),
        borderRadius: BorderRadius.circular(22),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'OWNER OVERVIEW',
                  style: text.labelSmall?.copyWith(
                    color: colors.onHero,
                    letterSpacing: 1.4,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'Your shop at a glance',
                  style: text.headlineSmall?.copyWith(
                    color: colors.onHero,
                    fontWeight: FontWeight.w800,
                    height: 1.15,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  'View sales, profit and stock from your paired shop.',
                  style: text.bodyMedium?.copyWith(
                    color: colors.onHero,
                    height: 1.35,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          ExcludeSemantics(
            child: Container(
              width: 54,
              height: 54,
              decoration: BoxDecoration(
                color: colors.onHero.withValues(alpha: 0.14),
                borderRadius: BorderRadius.circular(17),
              ),
              child: Icon(Icons.insights_rounded, color: colors.onHero, size: 30),
            ),
          ),
        ],
      ),
    );
  }
}

YuvaColors yuvaColorsOf(BuildContext context) {
  final ext = Theme.of(context).extension<YuvaColors>();
  if (ext != null) return ext;
  return Theme.of(context).brightness == Brightness.dark
      ? YuvaColors.dark
      : YuvaColors.light;
}

class StatusBanner extends StatelessWidget {
  const StatusBanner({
    super.key,
    required this.message,
    required this.isCachedFallback,
  });

  final String message;
  final bool isCachedFallback;

  @override
  Widget build(BuildContext context) {
    final yuva = yuvaColorsOf(context);
    final bg = isCachedFallback ? yuva.warningContainer : yuva.dangerContainer;
    final fg = isCachedFallback ? yuva.warning : yuva.danger;

    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: fg.withValues(alpha: 0.28)),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(
              isCachedFallback
                  ? Icons.cloud_off_rounded
                  : Icons.error_outline_rounded,
              color: fg,
              size: 20,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                message,
                style: TextStyle(
                  color: fg,
                  fontWeight: FontWeight.w600,
                  height: 1.35,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class FreshnessBar extends StatelessWidget {
  const FreshnessBar({
    super.key,
    required this.captureText,
    required this.isPaired,
    required this.isStale,
  });

  final String captureText;
  final bool isPaired;
  final bool isStale;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final yuva = yuvaColorsOf(context);
    final statusColor = isStale ? yuva.warning : yuva.success;
    final statusBg = isStale ? yuva.warningContainer : yuva.successContainer;

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainer,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: yuva.cardBorder),
      ),
      child: Row(
        children: [
          Icon(
            Icons.schedule_rounded,
            size: 16,
            color: theme.colorScheme.onSurfaceVariant,
          ),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              captureText,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurface,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
          const SizedBox(width: 6),
          _PillBadge(
            icon: isPaired ? Icons.wifi_rounded : Icons.lock_rounded,
            label: isPaired ? 'LAN' : 'HTTPS',
            background: theme.colorScheme.secondaryContainer,
            foreground: theme.colorScheme.onSecondaryContainer,
          ),
          const SizedBox(width: 4),
          _PillBadge(
            icon: isStale ? Icons.sync_problem_rounded : Icons.autorenew_rounded,
            label: isStale ? 'Cached' : '15s',
            background: statusBg,
            foreground: statusColor,
          ),
        ],
      ),
    );
  }
}

class _PillBadge extends StatelessWidget {
  const _PillBadge({
    required this.icon,
    required this.label,
    required this.background,
    required this.foreground,
  });

  final IconData icon;
  final String label;
  final Color background;
  final Color foreground;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: foreground),
          const SizedBox(width: 5),
          Text(
            label,
            style: TextStyle(
              color: foreground,
              fontSize: 12,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}

class SalesSummaryCard extends StatelessWidget {
  const SalesSummaryCard({
    super.key,
    required this.revenueTotal,
    required this.profitTotal,
    required this.shownDays,
    required this.totalDays,
  });

  final String revenueTotal;
  final String profitTotal;
  final int shownDays;
  final int totalDays;

  @override
  Widget build(BuildContext context) {
    final yuva = yuvaColorsOf(context);

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          colors: [yuva.heroStart, yuva.heroEnd],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(14),
        boxShadow: [
          BoxShadow(
            color: yuva.heroStart.withValues(alpha: 0.18),
            blurRadius: 10,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                Icons.trending_up_rounded,
                color: yuva.onHero.withValues(alpha: 0.9),
                size: 16,
              ),
              const SizedBox(width: 6),
              Text(
                'Daily sales',
                style: TextStyle(
                  color: yuva.onHero.withValues(alpha: 0.9),
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const Spacer(),
              Text(
                '$shownDays/$totalDays days',
                style: TextStyle(
                  color: yuva.onHero.withValues(alpha: 0.85),
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Shown sales ₹$revenueTotal   •   Profit ₹$profitTotal',
            style: TextStyle(
              color: yuva.onHero,
              fontSize: 15,
              fontWeight: FontWeight.w700,
              fontFeatures: const [FontFeature.tabularFigures()],
            ),
          ),
        ],
      ),
    );
  }
}

class SaleRowCard extends StatelessWidget {
  const SaleRowCard({
    super.key,
    required this.day,
    required this.profit,
    required this.revenue,
  });

  final String day;
  final Object? profit;
  final Object? revenue;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final yuva = yuvaColorsOf(context);

    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      foregroundDecoration: pencilOutline(context),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerLow,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: yuva.cardBorder),
      ),
      child: ListTile(
        dense: true,
        visualDensity: VisualDensity.compact,
        contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 0),
        leading: Container(
          width: 34,
          height: 34,
          decoration: BoxDecoration(
            color: theme.colorScheme.primaryContainer,
            borderRadius: BorderRadius.circular(8),
          ),
          child: Icon(
            Icons.receipt_long_rounded,
            size: 18,
            color: theme.colorScheme.onPrimaryContainer,
          ),
        ),
        title: Text(
          day,
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        subtitle: Text(
          'Profit ₹$profit',
          style: TextStyle(
            color: yuva.success,
            fontWeight: FontWeight.w600,
            fontFeatures: const [FontFeature.tabularFigures()],
          ),
        ),
        trailing: Text(
          '₹$revenue',
          style: theme.textTheme.titleSmall?.copyWith(
            fontWeight: FontWeight.w700,
            fontFeatures: const [FontFeature.tabularFigures()],
          ),
        ),
      ),
    );
  }
}

class StockProductRow extends StatelessWidget {
  const StockProductRow({
    super.key,
    required this.name,
    required this.code,
    required this.quantityLabel,
    required this.units,
  });

  final String name;
  final String code;
  final String quantityLabel;
  final num units;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final yuva = yuvaColorsOf(context);

    final bool soldOut = units <= 0;
    final bool lowStock = units > 0 && units <= 5;
    final Color qtyBg = soldOut
        ? yuva.dangerContainer
        : lowStock
            ? yuva.warningContainer
            : yuva.successContainer;
    final Color qtyFg = soldOut
        ? yuva.danger
        : lowStock
            ? yuva.warning
            : yuva.success;

    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      foregroundDecoration: pencilOutline(context),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerLow,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: yuva.cardBorder),
      ),
      child: ListTile(
        dense: true,
        visualDensity: VisualDensity.compact,
        contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 0),
        title: Text(
          name,
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        subtitle: Text(
          code,
          style: TextStyle(
            color: theme.colorScheme.onSurfaceVariant,
          ),
        ),
        trailing: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
          decoration: BoxDecoration(
            color: qtyBg,
            borderRadius: BorderRadius.circular(999),
          ),
          child: Text(
            quantityLabel,
            style: TextStyle(
              color: qtyFg,
              fontWeight: FontWeight.w700,
              fontFeatures: const [FontFeature.tabularFigures()],
            ),
          ),
        ),
      ),
    );
  }
}

class EmptyStateCard extends StatelessWidget {
  const EmptyStateCard({
    super.key,
    required this.icon,
    required this.message,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String message;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final yuva = yuvaColorsOf(context);

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 24),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainer,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: yuva.cardBorder),
      ),
      child: Column(
        children: [
          Icon(
            icon,
            size: 32,
            color: theme.colorScheme.onSurfaceVariant,
          ),
          const SizedBox(height: 10),
          Text(
            message,
            textAlign: TextAlign.center,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
              fontWeight: FontWeight.w600,
            ),
          ),
          if (actionLabel != null && onAction != null) ...[
            const SizedBox(height: 12),
            OutlinedButton(
              onPressed: onAction,
              child: Text(actionLabel!),
            ),
          ],
        ],
      ),
    );
  }
}
