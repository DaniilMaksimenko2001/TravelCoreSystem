using System.Net.Http.Json;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class ReportsService
    {
        public static async Task<List<BookingCountryReportDto>> GetBookingsAsync(
            DateOnly? dateFrom, DateOnly? dateTo)
        {
            var parameters = new List<string>();
            if (dateFrom is DateOnly from)
                parameters.Add($"date_from={from:yyyy-MM-dd}");
            if (dateTo is DateOnly to)
                parameters.Add($"date_to={to:yyyy-MM-dd}");
            var url = "reports/bookings";
            if (parameters.Count > 0)
                url += "?" + string.Join("&", parameters);

            using var response = await ApiClient.Http.GetAsync(url);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await response.Content.ReadFromJsonAsync<List<BookingCountryReportDto>>() ?? new();
        }
    }
}
