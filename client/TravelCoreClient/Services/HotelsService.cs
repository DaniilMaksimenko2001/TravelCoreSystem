using System.Net.Http.Json;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class HotelsService
    {
        public static async Task<PageResult<HotelDto>> GetPageAsync(
            int page = 1,
            int size = 100,
            int? countryId = null,
            string? search = null,
            CancellationToken cancellationToken = default)
        {
            var url = $"hotels?page={page}&size={size}";
            if (countryId.HasValue)
                url += $"&country_id={countryId.Value}";
            if (!string.IsNullOrWhiteSpace(search))
                url += $"&search={Uri.EscapeDataString(search)}";

            using var response = await ApiClient.Http.GetAsync(url, cancellationToken);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await response.Content.ReadFromJsonAsync<PageResult<HotelDto>>(
                cancellationToken: cancellationToken) ?? new();
        }
    }
}
