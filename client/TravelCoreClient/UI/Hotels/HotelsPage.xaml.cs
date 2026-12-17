using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Threading;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class HotelsPage : Page
    {
        private readonly DispatcherTimer _searchTimer;
        private readonly Dictionary<int, string> _countryNames = new();
        private readonly int? _initialCountryId;
        private readonly string _initialSearch;
        private CancellationTokenSource? _requestCancellation;
        private int _requestVersion;
        private bool _isReady;
        private bool _isResetting;
        private bool _isInitialized;

        public HotelsPage(int? countryId = null, string? search = null)
        {
            _initialCountryId = countryId;
            _initialSearch = search ?? "";
            InitializeComponent();
            _searchTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
            _searchTimer.Tick += SearchTimer_Tick;
            Loaded += HotelsPage_Loaded;
            Unloaded += HotelsPage_Unloaded;
        }

        private async void HotelsPage_Loaded(object sender, RoutedEventArgs e)
        {
            if (_isInitialized)
            {
                await LoadHotelsAsync();
                return;
            }

            _isReady = false;
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var countries = await LoadCountriesAsync();
                _countryNames.Clear();
                foreach (var country in countries)
                    _countryNames[country.Id] = country.Name;

                CountryComboBox.ItemsSource = new[]
                    {
                        new CountryFilterOption(null, "Все страны")
                    }
                    .Concat(countries
                        .OrderBy(country => country.Name)
                        .Select(country => new CountryFilterOption(country.Id, country.Name)))
                    .ToList();
                SearchBox.Text = _initialSearch;
                CountryComboBox.SelectedItem = CountryComboBox.Items
                    .Cast<CountryFilterOption>()
                    .FirstOrDefault(option => option.Id == _initialCountryId)
                    ?? CountryComboBox.Items[0] as CountryFilterOption;
                _isReady = true;
                _isInitialized = true;
                await LoadHotelsAsync();
            }
            catch (Exception ex)
            {
                ShowError(ex, "Не удалось загрузить отели.");
            }
            finally
            {
                SetBusy(false);
            }
        }

        private static async Task<List<CountryDto>> LoadCountriesAsync()
        {
            var countries = new List<CountryDto>();
            var page = 1;
            int total;
            int receivedCount;
            do
            {
                var result = await CountriesService.GetPageAsync(page: page, size: 100);
                countries.AddRange(result.Items);
                total = result.Total;
                receivedCount = result.Items.Count;
                page++;
            }
            while (countries.Count < total && receivedCount > 0);

            return countries;
        }

        private async Task LoadHotelsAsync()
        {
            CancelActiveRequest();
            var cancellation = new CancellationTokenSource();
            _requestCancellation = cancellation;
            var version = ++_requestVersion;
            var selectedCountry = CountryComboBox.SelectedItem as CountryFilterOption;
            var countryId = selectedCountry?.Id;
            var search = SearchBox.Text.Trim();

            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var hotels = new List<HotelDto>();
                var page = 1;
                int total;
                int receivedCount;
                do
                {
                    var result = await HotelsService.GetPageAsync(
                        page, 100, countryId, search, cancellation.Token);
                    hotels.AddRange(result.Items);
                    total = result.Total;
                    receivedCount = result.Items.Count;
                    page++;
                }
                while (hotels.Count < total && receivedCount > 0);

                if (version != _requestVersion) return;
                foreach (var hotel in hotels)
                    hotel.CountryName = _countryNames.TryGetValue(hotel.CountryId, out var name)
                        ? name
                        : $"Страна #{hotel.CountryId}";
                HotelsGrid.ItemsSource = hotels;
                CountryInfoButton.IsEnabled = false;
                EmptyState.Text = "По заданным фильтрам отели не найдены.";
                EmptyState.Visibility = hotels.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
                StatusText.Text = $"Показано отелей: {hotels.Count}";
            }
            catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
            {
            }
            catch (Exception ex)
            {
                if (version == _requestVersion)
                    ShowError(ex, "Не удалось загрузить отели.");
            }
            finally
            {
                if (version == _requestVersion)
                    SetBusy(false);
                if (ReferenceEquals(_requestCancellation, cancellation))
                    _requestCancellation = null;
                cancellation.Dispose();
            }
        }

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (!_isReady || _isResetting) return;
            CancelActiveRequest();
            SetBusy(false);
            _searchTimer.Stop();
            _searchTimer.Start();
        }

        private async void SearchTimer_Tick(object? sender, EventArgs e)
        {
            _searchTimer.Stop();
            await LoadHotelsAsync();
        }

        private async void CountryComboBox_SelectionChanged(
            object sender, SelectionChangedEventArgs e)
        {
            if (_isReady && !_isResetting)
                await LoadHotelsAsync();
        }

        private async void Reset_Click(object sender, RoutedEventArgs e)
        {
            _isResetting = true;
            _searchTimer.Stop();
            SearchBox.Clear();
            CountryComboBox.SelectedIndex = 0;
            _isResetting = false;
            if (_isReady)
                await LoadHotelsAsync();
        }

        private void HotelsGrid_SelectionChanged(object sender, SelectionChangedEventArgs e) =>
            CountryInfoButton.IsEnabled = HotelsGrid.SelectedItem is HotelDto;

        private void CountryLink_Click(object sender, RoutedEventArgs e)
        {
            if (sender is Hyperlink { Tag: int countryId })
                OpenCountry(countryId);
            e.Handled = true;
        }

        private void HotelsGrid_DoubleClick(object sender, MouseButtonEventArgs e)
        {
            if (HotelsGrid.SelectedItem is HotelDto hotel)
            {
                OpenCountry(hotel.CountryId);
                e.Handled = true;
            }
        }

        private void CountryInfo_Click(object sender, RoutedEventArgs e)
        {
            if (HotelsGrid.SelectedItem is HotelDto hotel)
                OpenCountry(hotel.CountryId);
        }

        private void OpenCountry(int countryId)
        {
            var selectedCountry = CountryComboBox.SelectedItem as CountryFilterOption;
            NavigationService?.Navigate(new CountryDetailsPage(
                countryId,
                selectedCountry?.Id,
                SearchBox.Text));
        }

        private void HotelsPage_Unloaded(object sender, RoutedEventArgs e)
        {
            _searchTimer.Stop();
            CancelActiveRequest();
        }

        private void CancelActiveRequest()
        {
            _requestCancellation?.Cancel();
            _requestVersion++;
        }

        private void SetBusy(bool busy)
        {
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
        }

        private void ShowError(Exception ex, string status)
        {
            if (ApiErrors.IsUnauthorized(ex)) return;
            ErrorText.Text = ApiErrors.Describe(ex);
            ErrorBanner.Visibility = Visibility.Visible;
            StatusText.Text = status;
            HotelsGrid.ItemsSource = null;
            EmptyState.Text = "Данные не загружены.";
            EmptyState.Visibility = Visibility.Visible;
        }

        private sealed record CountryFilterOption(int? Id, string Name);
    }
}
