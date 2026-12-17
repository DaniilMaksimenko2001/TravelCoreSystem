using System.Net.Http.Json;
using System.Text.Json;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class ReportsService
    {
        public static Task<List<BookingMonthReportDto>> GetBookingsByMonthAsync(
            DateOnly? dateFrom,
            DateOnly? dateTo,
            CancellationToken cancellationToken = default) =>
            GetAsync<List<BookingMonthReportDto>>(
                BuildUrl("reports/bookings-by-month", dateFrom, dateTo),
                cancellationToken);

        public static Task<CountryRevenueReportDto> GetRevenueByCountryAsync(
            DateOnly? dateFrom,
            DateOnly? dateTo,
            int topN = 10,
            CancellationToken cancellationToken = default) =>
            GetAsync<CountryRevenueReportDto>(
                BuildUrl("reports/revenue-by-country", dateFrom, dateTo, topN),
                cancellationToken);

        public static Task<BookingStatusReportDto> GetBookingStatusShareAsync(
            DateOnly? dateFrom,
            DateOnly? dateTo,
            CancellationToken cancellationToken = default) =>
            GetAsync<BookingStatusReportDto>(
                BuildUrl("reports/booking-status-share", dateFrom, dateTo),
                cancellationToken);

        private static string BuildUrl(
            string path, DateOnly? dateFrom, DateOnly? dateTo, int? topN = null)
        {
            var parameters = new List<string>();
            if (dateFrom is DateOnly from)
                parameters.Add($"date_from={from:yyyy-MM-dd}");
            if (dateTo is DateOnly to)
                parameters.Add($"date_to={to:yyyy-MM-dd}");
            if (topN is int limit)
                parameters.Add($"top_n={limit}");

            if (parameters.Count > 0)
                path += "?" + string.Join("&", parameters);
            return path;
        }

        private static async Task<T> GetAsync<T>(
            string url, CancellationToken cancellationToken)
        {
            using var response = await ApiClient.Http.GetAsync(url, cancellationToken);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await response.Content.ReadFromJsonAsync<T>(
                cancellationToken: cancellationToken)
                ?? throw new JsonException("Сервер не вернул данные отчёта.");
        }
    }
}
