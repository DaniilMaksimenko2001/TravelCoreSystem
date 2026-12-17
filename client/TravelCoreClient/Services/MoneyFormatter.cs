using System.Globalization;
using System.Windows.Data;

namespace TravelCoreClient.Services
{
    public static class MoneyFormatter
    {
        private static readonly CultureInfo RussianCulture =
            CultureInfo.GetCultureInfo("ru-RU");

        public static string FormatRoubles(decimal amount) => Format(amount, "RUB");

        public static string Format(decimal amount, string currencyCode)
        {
            var number = amount.ToString("N2", RussianCulture);
            var suffix = currencyCode.ToUpperInvariant() switch
            {
                "RUB" => "₽",
                "USD" => "$",
                "EUR" => "€",
                _ => currencyCode.ToUpperInvariant()
            };
            return $"{number} {suffix}";
        }
    }

    public sealed class PriceConverter : IValueConverter
    {
        public object Convert(
            object value, Type targetType, object parameter, CultureInfo culture) =>
            value is decimal amount ? MoneyFormatter.FormatRoubles(amount) : "";

        public object ConvertBack(
            object value, Type targetType, object parameter, CultureInfo culture) =>
            throw new NotSupportedException();
    }
}
