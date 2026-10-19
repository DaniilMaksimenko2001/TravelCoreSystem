using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Threading.Tasks;

using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class TourCreatePage : Page
    {
        private List<CountryDto> _countries = new();
        private List<ClientDto> _clients = new();
        private bool _loaded;
        private bool _clientsLoaded;
        private bool _busy;

        public TourCreatePage()
        {
            InitializeComponent();
            TypeBox.SelectionChanged += TypeBox_SelectionChanged;
            TypeBox.SelectedIndex = 0;
            UpdateTypeFields();
        }

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            if (_loaded)
                return;

            _loaded = true;
            await LoadReferenceDataAsync();
        }

        private async Task LoadReferenceDataAsync()
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            ErrorText.Text = "";
            StatusText.Text = "Загрузка справочников…";

            try
            {
                var countries = new List<CountryDto>();
                var page = 1;
                int total;
                int received;
                do
                {
                    var result = await CountriesService.GetPageAsync(page, 100);
                    countries.AddRange(result.Items);
                    total = result.Total;
                    received = result.Items.Count;
                    page++;
                }
                while (countries.Count < total && received > 0);

                _countries = countries;
                CountryBox.ItemsSource = _countries;
                if (_countries.Count == 0)
                    ShowError("Справочник стран пуст. Создать тур без выбранной страны нельзя.");
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                    ShowError($"Не удалось загрузить страны. {ApiErrors.Describe(ex)}");
            }

            if (SelectedType == "custom")
                await LoadClientsAsync();

            StatusText.Text = _countries.Count == 0
                ? "Для создания тура выберите доступную страну."
                : "Справочники загружены.";
            SetBusy(false);
        }

        private async Task LoadClientsAsync()
        {
            if (_clientsLoaded)
                return;

            try
            {
                _clients = await ClientsService.GetAllAsync();
                _clientsLoaded = true;
                ClientBox.ItemsSource = _clients;
                if (_clients.Count == 0)
                    ShowError("Список клиентов пуст. Для индивидуального тура нужен существующий клиент.");
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                    ShowError($"Не удалось загрузить клиентов. {ApiErrors.Describe(ex)}");
            }
        }

        private async void TypeBox_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            UpdateTypeFields();
            if (SelectedType == "custom" && !_clientsLoaded && !_busy)
            {
                SetBusy(true);
                await LoadClientsAsync();
                StatusText.Text = _clients.Count == 0
                    ? "Для индивидуального тура нужен существующий клиент."
                    : "Список клиентов загружен.";
                SetBusy(false);
            }
        }

        private string SelectedType =>
            (TypeBox.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? "hot";

        private void UpdateTypeFields()
        {
            if (HotFieldsPanel is null || CustomFieldsPanel is null)
                return;

            var isHot = SelectedType == "hot";
            HotFieldsPanel.Visibility = isHot ? Visibility.Visible : Visibility.Collapsed;
            CustomFieldsPanel.Visibility = isHot ? Visibility.Collapsed : Visibility.Visible;
        }

        private async void Create_Click(object sender, RoutedEventArgs e)
        {
            ErrorBanner.Visibility = Visibility.Collapsed;
            ErrorText.Text = "";

            if (!TryBuildRequest(out var request, out var validationMessage))
            {
                ShowError(validationMessage);
                return;
            }

            SetBusy(true);
            StatusText.Text = "Создание тура…";
            try
            {
                var created = await ToursService.CreateAsync(request);
                MessageBox.Show(
                    $"Тур «{created.Name}» создан.",
                    "TravelCore",
                    MessageBoxButton.OK,
                    MessageBoxImage.Information);
                GoBack();
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                    ShowError($"Не удалось создать тур. {ApiErrors.Describe(ex)}");
                StatusText.Text = "Исправьте данные или повторите попытку.";
            }
            finally
            {
                SetBusy(false);
            }
        }

        private bool TryBuildRequest(out TourCreateRequest request, out string error)
        {
            request = new TourCreateRequest();
            error = "";

            var name = NameBox.Text.Trim();
            if (name.Length == 0)
                return Fail("Введите название тура.", out error);
            if (CountryBox.SelectedItem is not CountryDto country)
                return Fail("Выберите страну тура.", out error);
            if (StartDatePicker.SelectedDate is not DateTime startDate
                || EndDatePicker.SelectedDate is not DateTime endDate)
                return Fail("Укажите даты начала и окончания тура.", out error);
            if (endDate.Date < startDate.Date)
                return Fail("Дата окончания не может быть раньше даты начала.", out error);
            if (!int.TryParse(DurationBox.Text, NumberStyles.None, CultureInfo.CurrentCulture,
                    out var duration) || duration < 1)
                return Fail("Продолжительность должна быть положительным целым числом.", out error);
            if (!decimal.TryParse(BasePriceBox.Text, NumberStyles.Number, CultureInfo.CurrentCulture,
                    out var price) || price <= 0 || price > 9999999999.99m
                || decimal.Round(price, 2) != price)
                return Fail("Стоимость должна быть положительным числом не более чем с двумя знаками после запятой.", out error);

            request = new TourCreateRequest
            {
                Name = name,
                Description = string.IsNullOrWhiteSpace(DescriptionBox.Text)
                    ? null
                    : DescriptionBox.Text.Trim(),
                CountryId = country.Id,
                DurationDays = duration,
                BasePrice = price,
                IsActive = ActiveCheckBox.IsChecked == true,
                Type = SelectedType,
                StartDate = DateOnly.FromDateTime(startDate.Date),
                EndDate = DateOnly.FromDateTime(endDate.Date)
            };

            if (SelectedType == "hot")
            {
                if (!int.TryParse(SeatsBox.Text, NumberStyles.None, CultureInfo.CurrentCulture,
                        out var seats) || seats < 1)
                    return Fail("Для готового тура укажите количество мест (не менее 1).", out error);
                if (HotUntilPicker.SelectedDate is not DateTime hotUntil)
                    return Fail("Укажите срок действия специального предложения.", out error);
                if (hotUntil.Date > startDate.Date)
                    return Fail("Срок действия предложения не может быть позже даты начала тура.", out error);

                request.SeatsTotal = seats;
                request.HotUntil = DateOnly.FromDateTime(hotUntil.Date);
            }
            else
            {
                if (ClientBox.SelectedItem is not ClientDto client)
                    return Fail("Выберите клиента-владельца индивидуального тура.", out error);

                request.ClientId = client.Id;
            }

            return true;
        }

        private static bool Fail(string message, out string error)
        {
            error = message;
            return false;
        }

        private void ShowError(string message)
        {
            ErrorText.Text = message;
            ErrorBanner.Visibility = Visibility.Visible;
        }

        private void SetBusy(bool busy)
        {
            _busy = busy;
            CancelButton.IsEnabled = !busy;
            CreateButton.IsEnabled = !busy && _countries.Count > 0
                && (SelectedType != "custom" || _clientsLoaded && _clients.Count > 0);
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
        }

        private void Cancel_Click(object sender, RoutedEventArgs e) => GoBack();

        private void GoBack()
        {
            if (NavigationService?.CanGoBack == true)
                NavigationService.GoBack();
            else
                NavigationService?.Navigate(new ToursPage());
        }
    }
}