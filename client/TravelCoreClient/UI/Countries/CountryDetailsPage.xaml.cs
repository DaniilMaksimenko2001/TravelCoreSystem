using System.Collections.ObjectModel;
using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class CountryDetailsPage : Page
    {
        private readonly int _countryId;
        private readonly int? _returnCountryId;
        private readonly string _returnSearch;
        private readonly ObservableCollection<HotelDto> _hotels = new();
        private int _nextPage = 1;
        private int _total;
        private bool _isLoading;

        public CountryDetailsPage(
            int countryId,
            int? returnCountryId,
            string returnSearch)
        {
            _countryId = countryId;
            _returnCountryId = returnCountryId;
            _returnSearch = returnSearch;
            InitializeComponent();
            HotelsGrid.ItemsSource = _hotels;
            Loaded += Page_Loaded;
        }

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var country = await CountriesService.GetByIdAsync(_countryId);
                if (country is null)
                    throw new InvalidOperationException("Сервер не вернул данные страны.");

                CountryTitle.Text = country.Name;
                CountryIdText.Text = country.Id.ToString();
                CountryNameText.Text = country.Name;
                CountryCodeText.Text = country.Code;
                await LoadHotelsPageAsync();
            }
            catch (Exception ex)
            {
                ShowError(ex, "Не удалось загрузить информацию о стране.");
            }
            finally
            {
                SetBusy(false);
            }
        }

        private async Task LoadHotelsPageAsync()
        {
            if (_isLoading) return;
            _isLoading = true;
            SetBusy(true);
            try
            {
                var result = await HotelsService.GetPageAsync(
                    page: _nextPage, size: 100, countryId: _countryId);
                foreach (var hotel in result.Items)
                {
                    hotel.CountryName = CountryNameText.Text;
                    _hotels.Add(hotel);
                }

                _total = result.Total;
                _nextPage++;
                EmptyState.Visibility = _hotels.Count == 0
                    ? Visibility.Visible
                    : Visibility.Collapsed;
                StatusText.Text = $"Показано отелей: {_hotels.Count} из {_total}";
                LoadMoreButton.Visibility = _hotels.Count < _total
                    ? Visibility.Visible
                    : Visibility.Collapsed;
            }
            catch (Exception ex)
            {
                ShowError(ex, "Не удалось загрузить отели страны.");
            }
            finally
            {
                _isLoading = false;
                SetBusy(false);
            }
        }

        private async void LoadMore_Click(object sender, RoutedEventArgs e) =>
            await LoadHotelsPageAsync();

        private void Back_Click(object sender, RoutedEventArgs e)
        {
            if (NavigationService?.CanGoBack == true)
            {
                NavigationService.GoBack();
                return;
            }

            NavigationService?.Navigate(new HotelsPage(_returnCountryId, _returnSearch));
        }

        private void SetBusy(bool busy)
        {
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            LoadMoreButton.IsEnabled = !busy;
        }

        private void ShowError(Exception ex, string status)
        {
            ErrorText.Text = ApiErrors.Describe(ex);
            ErrorBanner.Visibility = Visibility.Visible;
            StatusText.Text = status;
            if (_hotels.Count == 0)
            {
                EmptyState.Text = "Данные не загружены.";
                EmptyState.Visibility = Visibility.Visible;
            }
        }
    }
}
